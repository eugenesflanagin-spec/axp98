/* axp98 - runs a simple Alpha console program: a test tool, not the way to run real programs
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#include "host.h"
#include <getopt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FAILED 125

static int usage(FILE *f)
{
    fputs("Usage: axprun [options] program.exe [arguments]\n"
          "Runs an Alpha console program with a small built-in set of Windows functions (test tool).\n\n"
          "  --dll-dir DIR    look for Alpha DLLs in DIR and run them as guest code (can be repeated)\n"
          "  --list-imports   show what the program imports, then stop\n"
          "  --trace          print every instruction to standard error\n"
          "  --calls          print every call of a built-in function to standard error\n"
          "  --max N          stop after N instructions\n"
          "  --help           this text\n\n"
          "The exit code is that of the program (its low 8 bits), or 125 when it could not be run to its end.\n", f);
    return f == stdout ? 0 : FAILED;
}

static int list_imports(const char *path)
{
    char err[AXP_PE_ERR_SIZE];
    FILE *f = fopen(path, "rb");
    uint8_t *data = NULL;
    long size;
    axp_pe *pe;

    if (!f || fseek(f, 0, SEEK_END) || (size = ftell(f)) < 0 || !(data = malloc((size_t)size + 1)) ||
        fseek(f, 0, SEEK_SET) || fread(data, 1, (size_t)size, f) != (size_t)size) {
        fprintf(stderr, "axprun: cannot read %s\n", path);
        if (f) fclose(f);
        free(data);
        return FAILED;
    }
    fclose(f);
    pe = axp_pe_load(data, (size_t)size, NULL, 0, err, sizeof(err));
    free(data);
    if (!pe) {
        fprintf(stderr, "axprun: %s: %s\n", path, err);
        return FAILED;
    }
    for (uint32_t i = 0; i < pe->import_count; i++) {
        const axp_pe_import *imp = &pe->imports[i];
        if (imp->name) printf("%s %s\n", imp->dll, imp->name);
        else           printf("%s #%u\n", imp->dll, imp->ordinal);
    }
    axp_pe_free(pe);
    return 0;
}

static int run(host *h, const char *path, int argc, char **args)
{
    char err[AXP_PE_ERR_SIZE];
    uint64_t result = 0;
    const axp_module *program = host_load_file(h, path, argc, args, err, sizeof(err));

    if (!program) {
        fprintf(stderr, "axprun: %s\n", err);
        return FAILED;
    }
    if (!program->pe->entry || program->pe->characteristics & AXP_PE_DLL) {
        fprintf(stderr, "axprun: %s is not a program\n", path);
        return FAILED;
    }
    h->cpu.r[AXP_GP] = program->pe->global_ptr;
    if (host_start_dlls(h) && host_call(h, program->pe->entry, 0, NULL, &result)) return (int)(result & 0xff);
    if (!h->stop_reason[0]) return (int)(h->exit_code & 0xff);
    fprintf(stderr, "axprun: %s\n", h->stop_reason);
    return FAILED;
}

int main(int argc, char **argv)
{
    enum { DLL_DIR = 1, LIST, TRACE, CALLS, MAX, HELP };
    static const struct option options[] = {
        { "dll-dir", required_argument, NULL, DLL_DIR }, { "list-imports", no_argument, NULL, LIST },
        { "trace", no_argument, NULL, TRACE }, { "calls", no_argument, NULL, CALLS },
        { "max", required_argument, NULL, MAX }, { "help", no_argument, NULL, HELP }, { NULL, 0, NULL, 0 } };
    static host h;
    int o, list = 0, code;
    char *end;

    if (!host_init(&h)) {                                    /* first of all, while the low addresses are free */
        fputs("axprun: cannot reserve the address range below 2 GB\n", stderr);
        return FAILED;
    }
    while ((o = getopt_long(argc, argv, "+", options, NULL)) != -1) {
        switch (o) {
        case DLL_DIR:
            if (h.ndll_dirs == sizeof(h.dll_dirs) / sizeof(h.dll_dirs[0])) return usage(stderr);
            h.dll_dirs[h.ndll_dirs++] = optarg;
            break;
        case LIST: list = 1; break;
        case TRACE: h.trace = 1; break;
        case CALLS: h.trace_calls = 1; break;
        case MAX:
            h.max_insns = strtoull(optarg, &end, 0);
            if (*end || !h.max_insns) return usage(stderr);
            break;
        case HELP: return usage(stdout);
        default: return usage(stderr);
        }
    }
    if (optind == argc) return usage(stderr);
    if (list) {
        host_free(&h);
        return list_imports(argv[optind]);
    }
    code = run(&h, argv[optind], argc - optind - 1, argv + optind + 1);
    host_free(&h);
    return code;
}
