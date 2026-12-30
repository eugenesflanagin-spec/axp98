/* axp98 - Alpha disassembler, one instruction at a time
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Mnemonics follow the Alpha Architecture Handbook, version 4, tables C-2 to C-14. Registers have their Windows NT
 * names. Unknown encodings are printed as ".long 0x...", so the output is never empty. Every encoding is shown,
 * whatever features a given axp_cpu has enabled.
 */
#include "axp.h"
#include <stdio.h>

static const char reg_name[32][5] = {
    "v0", "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7", "s0", "s1", "s2", "s3", "s4", "s5", "fp",
    "a0", "a1", "a2", "a3", "a4", "a5", "t8", "t9", "t10", "t11", "ra", "t12", "at", "gp", "sp", "zero" };

typedef struct { uint8_t op, fn; char name[9]; } int_op;
static const int_op int_ops[] = {
    { 0x10, 0x00, "addl" },   { 0x10, 0x02, "s4addl" }, { 0x10, 0x09, "subl" },   { 0x10, 0x0b, "s4subl" },
    { 0x10, 0x0f, "cmpbge" }, { 0x10, 0x12, "s8addl" }, { 0x10, 0x1b, "s8subl" }, { 0x10, 0x1d, "cmpult" },
    { 0x10, 0x20, "addq" },   { 0x10, 0x22, "s4addq" }, { 0x10, 0x29, "subq" },   { 0x10, 0x2b, "s4subq" },
    { 0x10, 0x2d, "cmpeq" },  { 0x10, 0x32, "s8addq" }, { 0x10, 0x3b, "s8subq" }, { 0x10, 0x3d, "cmpule" },
    { 0x10, 0x40, "addl/v" }, { 0x10, 0x49, "subl/v" }, { 0x10, 0x4d, "cmplt" },  { 0x10, 0x60, "addq/v" },
    { 0x10, 0x69, "subq/v" }, { 0x10, 0x6d, "cmple" },
    { 0x11, 0x00, "and" },    { 0x11, 0x08, "bic" },    { 0x11, 0x14, "cmovlbs" }, { 0x11, 0x16, "cmovlbc" },
    { 0x11, 0x20, "bis" },    { 0x11, 0x24, "cmoveq" }, { 0x11, 0x26, "cmovne" }, { 0x11, 0x28, "ornot" },
    { 0x11, 0x40, "xor" },    { 0x11, 0x44, "cmovlt" }, { 0x11, 0x46, "cmovge" }, { 0x11, 0x48, "eqv" },
    { 0x11, 0x61, "amask" },  { 0x11, 0x64, "cmovle" }, { 0x11, 0x66, "cmovgt" }, { 0x11, 0x6c, "implver" },
    { 0x12, 0x02, "mskbl" },  { 0x12, 0x06, "extbl" },  { 0x12, 0x0b, "insbl" },  { 0x12, 0x12, "mskwl" },
    { 0x12, 0x16, "extwl" },  { 0x12, 0x1b, "inswl" },  { 0x12, 0x22, "mskll" },  { 0x12, 0x26, "extll" },
    { 0x12, 0x2b, "insll" },  { 0x12, 0x30, "zap" },    { 0x12, 0x31, "zapnot" }, { 0x12, 0x32, "mskql" },
    { 0x12, 0x34, "srl" },    { 0x12, 0x36, "extql" },  { 0x12, 0x39, "sll" },    { 0x12, 0x3b, "insql" },
    { 0x12, 0x3c, "sra" },    { 0x12, 0x52, "mskwh" },  { 0x12, 0x57, "inswh" },  { 0x12, 0x5a, "extwh" },
    { 0x12, 0x62, "msklh" },  { 0x12, 0x67, "inslh" },  { 0x12, 0x6a, "extlh" },  { 0x12, 0x72, "mskqh" },
    { 0x12, 0x77, "insqh" },  { 0x12, 0x7a, "extqh" },
    { 0x13, 0x00, "mull" },   { 0x13, 0x20, "mulq" },   { 0x13, 0x30, "umulh" },  { 0x13, 0x40, "mull/v" },
    { 0x13, 0x60, "mulq/v" },
    { 0x1c, 0x00, "sextb" },  { 0x1c, 0x01, "sextw" },  { 0x1c, 0x30, "ctpop" },  { 0x1c, 0x31, "perr" },
    { 0x1c, 0x32, "ctlz" },   { 0x1c, 0x33, "cttz" },   { 0x1c, 0x34, "unpkbw" }, { 0x1c, 0x35, "unpkbl" },
    { 0x1c, 0x36, "pkwb" },   { 0x1c, 0x37, "pklb" },   { 0x1c, 0x38, "minsb8" }, { 0x1c, 0x39, "minsw4" },
    { 0x1c, 0x3a, "minub8" }, { 0x1c, 0x3b, "minuw4" }, { 0x1c, 0x3c, "maxub8" }, { 0x1c, 0x3d, "maxuw4" },
    { 0x1c, 0x3e, "maxsb8" }, { 0x1c, 0x3f, "maxsw4" }, { 0x1c, 0x70, "ftoit" },  { 0x1c, 0x78, "ftois" } };

/* Opcodes in memory format (0x08-0x0f, 0x20-0x2f) and branch format (0x30-0x3f) */
static const char mem_low[8][6]   = { "lda", "ldah", "ldbu", "ldq_u", "ldwu", "stw", "stb", "stq_u" };
static const char mem_high[16][6] = { "ldf", "ldg", "lds", "ldt", "stf", "stg", "sts", "stt",
                                      "ldl", "ldq", "ldl_l", "ldq_l", "stl", "stq", "stl_c", "stq_c" };
static const char branch_name[16][5] = { "br", "fbeq", "fblt", "fble", "bsr", "fbne", "fbge", "fbgt",
                                         "blbc", "beq", "blt", "ble", "blbs", "bne", "bge", "bgt" };

typedef struct { uint16_t code; char name[8]; } code_name;
static const code_name pal_names[] = { { 0x80, "bpt" }, { 0x83, "callsys" }, { 0x86, "imb" }, { 0xaa, "gentrap" },
                                       { 0xab, "rdteb" }, { 0xac, "kbpt" }, { 0xad, "callkd" } };
static const code_name misc_names[] = { { 0x0000, "trapb" }, { 0x0400, "excb" }, { 0x4000, "mb" }, { 0x4400, "wmb" },
                                        { 0x8000, "fetch" }, { 0xa000, "fetch_m" }, { 0xc000, "rpcc" },
                                        { 0xe000, "rc" }, { 0xe800, "ecb" }, { 0xf000, "rs" }, { 0xf800, "wh64" },
                                        { 0xfc00, "wh64en" } };

static const char *find_code(const code_name *t, size_t n, uint32_t code)
{
    for (size_t i = 0; i < n; i++)
        if (t[i].code == code) return t[i].name;
    return NULL;
}
#define FIND_CODE(table, code) find_code(table, sizeof(table) / sizeof((table)[0]), code)

/* ---- floating point operate ------------------------------------------------------------------------------ */

/* What the qualifier bits of an operation may say. Bits 6-7 of the function code are the rounding mode and bits
 * 8-10 the trap mode; tables C-3 and C-4 list which combinations exist. */
enum { TRAP_U = 1, TRAP_V = 2, TRAP_CMP = 4, TRAP_SUI = 8, ROUND = 16 };
enum { OPS_ABC, OPS_BC };
typedef struct { uint8_t op, base, rules, operands; char name[7]; } fp_op;
static const fp_op fp_ops[] = {
    { 0x14, 0x0a, TRAP_U | ROUND, OPS_BC, "sqrtf" },  { 0x14, 0x0b, TRAP_U | ROUND, OPS_BC, "sqrts" },
    { 0x14, 0x2a, TRAP_U | ROUND, OPS_BC, "sqrtg" },  { 0x14, 0x2b, TRAP_U | ROUND, OPS_BC, "sqrtt" },
    { 0x15, 0x00, TRAP_U | ROUND, OPS_ABC, "addf" },  { 0x15, 0x01, TRAP_U | ROUND, OPS_ABC, "subf" },
    { 0x15, 0x02, TRAP_U | ROUND, OPS_ABC, "mulf" },  { 0x15, 0x03, TRAP_U | ROUND, OPS_ABC, "divf" },
    { 0x15, 0x1e, TRAP_U | ROUND, OPS_BC, "cvtdg" },  { 0x15, 0x20, TRAP_U | ROUND, OPS_ABC, "addg" },
    { 0x15, 0x21, TRAP_U | ROUND, OPS_ABC, "subg" },  { 0x15, 0x22, TRAP_U | ROUND, OPS_ABC, "mulg" },
    { 0x15, 0x23, TRAP_U | ROUND, OPS_ABC, "divg" },  { 0x15, 0x25, TRAP_CMP, OPS_ABC, "cmpgeq" },
    { 0x15, 0x26, TRAP_CMP, OPS_ABC, "cmpglt" },      { 0x15, 0x27, TRAP_CMP, OPS_ABC, "cmpgle" },
    { 0x15, 0x2c, TRAP_U | ROUND, OPS_BC, "cvtgf" },  { 0x15, 0x2d, TRAP_U | ROUND, OPS_BC, "cvtgd" },
    { 0x15, 0x2f, TRAP_V | ROUND, OPS_BC, "cvtgq" },  { 0x15, 0x3c, ROUND, OPS_BC, "cvtqf" },
    { 0x15, 0x3e, ROUND, OPS_BC, "cvtqg" },
    { 0x16, 0x00, TRAP_U | ROUND, OPS_ABC, "adds" },  { 0x16, 0x01, TRAP_U | ROUND, OPS_ABC, "subs" },
    { 0x16, 0x02, TRAP_U | ROUND, OPS_ABC, "muls" },  { 0x16, 0x03, TRAP_U | ROUND, OPS_ABC, "divs" },
    { 0x16, 0x20, TRAP_U | ROUND, OPS_ABC, "addt" },  { 0x16, 0x21, TRAP_U | ROUND, OPS_ABC, "subt" },
    { 0x16, 0x22, TRAP_U | ROUND, OPS_ABC, "mult" },  { 0x16, 0x23, TRAP_U | ROUND, OPS_ABC, "divt" },
    { 0x16, 0x24, TRAP_CMP, OPS_ABC, "cmptun" },      { 0x16, 0x25, TRAP_CMP, OPS_ABC, "cmpteq" },
    { 0x16, 0x26, TRAP_CMP, OPS_ABC, "cmptlt" },      { 0x16, 0x27, TRAP_CMP, OPS_ABC, "cmptle" },
    { 0x16, 0x2c, TRAP_U | ROUND, OPS_BC, "cvtts" },  { 0x16, 0x2f, TRAP_V | ROUND, OPS_BC, "cvttq" },
    { 0x16, 0x3c, TRAP_SUI | ROUND, OPS_BC, "cvtqs" }, { 0x16, 0x3e, TRAP_SUI | ROUND, OPS_BC, "cvtqt" } };

/* Qualifier text for the trap mode, or NULL when the operation does not have that mode */
static const char *trap_text(const fp_op *o, unsigned trap)
{
    int vax = o->op == 0x15 || o->base == 0x0a || o->base == 0x2a;

    if (trap == 0) return "";
    if (o->rules & TRAP_CMP) return vax ? (trap == 4 ? "s" : NULL) : (trap == 5 ? "su" : NULL);
    if (o->rules & TRAP_SUI) return trap == 7 ? "sui" : NULL;
    if (!(o->rules & (TRAP_U | TRAP_V))) return NULL;
    switch (trap) {
    case 1: return o->rules & TRAP_V ? "v" : "u";
    case 4: return vax ? "s" : NULL;
    case 5: return o->rules & TRAP_V ? "sv" : "su";
    case 7: return vax ? NULL : o->rules & TRAP_V ? "svi" : "sui";
    }
    return NULL;
}

static int disasm_fp(char *buf, size_t size, uint32_t insn)
{
    static const char round_text[4][2] = { "c", "m", "", "d" };
    unsigned op = insn >> 26, fn = insn >> 5 & 0x7ff;
    unsigned a = insn >> 21 & 31, b = insn >> 16 & 31, c = insn & 31;

    if (op == 0x17) {
        static const char fcmov[6][3] = { "eq", "ne", "lt", "ge", "le", "gt" };
        static const char cpys[3][6] = { "cpys", "cpysn", "cpyse" };
        switch (fn) {
        case 0x010: return snprintf(buf, size, "%-8s f%u, f%u", "cvtlq", b, c);
        case 0x030: return snprintf(buf, size, "%-8s f%u, f%u", "cvtql", b, c);
        case 0x130: return snprintf(buf, size, "%-8s f%u, f%u", "cvtql/v", b, c);
        case 0x530: return snprintf(buf, size, "%-8s f%u, f%u", "cvtql/sv", b, c);
        case 0x020: case 0x021: case 0x022:
            return snprintf(buf, size, "%-8s f%u, f%u, f%u", cpys[fn - 0x20], a, b, c);
        case 0x024: return snprintf(buf, size, "%-8s f%u", "mt_fpcr", a);
        case 0x025: return snprintf(buf, size, "%-8s f%u", "mf_fpcr", a);
        case 0x02a: case 0x02b: case 0x02c: case 0x02d: case 0x02e: case 0x02f:
            return snprintf(buf, size, "fcmov%-3s f%u, f%u, f%u", fcmov[fn - 0x2a], a, b, c);
        }
        return -1;
    }
    if (op == 0x14) {
        const char *name = fn == 0x004 ? "itofs" : fn == 0x014 ? "itoff" : fn == 0x024 ? "itoft" : NULL;
        if (name) return snprintf(buf, size, "%-8s %s, f%u", name, reg_name[a], c);
    }
    if (op == 0x16 && (fn == 0x2ac || fn == 0x6ac))
        return snprintf(buf, size, "%-8s f%u, f%u", fn == 0x2ac ? "cvtst" : "cvtst/s", b, c);

    for (size_t i = 0; i < sizeof(fp_ops) / sizeof(fp_ops[0]); i++) {
        const fp_op *o = &fp_ops[i];
        unsigned round = fn >> 6 & 3, trap = fn >> 8;
        int vax = op == 0x15 || o->base == 0x0a || o->base == 0x2a;
        const char *traps;
        char full[16];

        if (o->op != op || o->base != (fn & 0x3f)) continue;
        if (round != 2 && (!(o->rules & ROUND) || (vax && round != 0))) return -1;
        if (!(traps = trap_text(o, trap))) return -1;
        snprintf(full, sizeof(full), "%s%s%s%s", o->name, *traps || round != 2 ? "/" : "", traps, round_text[round]);
        if (o->operands == OPS_BC) return snprintf(buf, size, "%-8s f%u, f%u", full, b, c);
        return snprintf(buf, size, "%-8s f%u, f%u, f%u", full, a, b, c);
    }
    return -1;
}

/* ---- everything else ------------------------------------------------------------------------------------- */

static int disasm_int(char *buf, size_t size, uint32_t insn)
{
    unsigned op = insn >> 26, fn = insn >> 5 & 0x7f;
    const char *a = reg_name[insn >> 21 & 31], *c = reg_name[insn & 31], *name = NULL;
    char b[8];

    for (size_t i = 0; i < sizeof(int_ops) / sizeof(int_ops[0]); i++)
        if (int_ops[i].op == op && int_ops[i].fn == fn) name = int_ops[i].name;
    if (!name) return -1;
    if (insn & 0x1000) snprintf(b, sizeof(b), "0x%x", insn >> 13 & 0xff);
    else               snprintf(b, sizeof(b), "%s", reg_name[insn >> 16 & 31]);

    if (op == 0x1c && fn >= 0x70) return snprintf(buf, size, "%-8s f%u, %s", name, insn >> 21 & 31, c);
    if (op == 0x11 && fn == 0x6c) return snprintf(buf, size, "%-8s %s", name, c);
    if ((op == 0x1c && fn != 0x31 && fn < 0x38) || (op == 0x11 && fn == 0x61))
        return snprintf(buf, size, "%-8s %s, %s", name, b, c);
    return snprintf(buf, size, "%-8s %s, %s, %s", name, a, b, c);
}

static int disasm_mem(char *buf, size_t size, uint32_t insn)
{
    unsigned op = insn >> 26, ra = insn >> 21 & 31;
    const char *name = op < 0x10 ? mem_low[op - 8] : mem_high[op - 0x20];
    int disp = (int16_t)insn;
    char a[8];

    if (op >= 0x20 && op < 0x28) snprintf(a, sizeof(a), "f%u", ra);
    else                         snprintf(a, sizeof(a), "%s", reg_name[ra]);
    return snprintf(buf, size, "%-8s %s, %s0x%x(%s)", name, a, disp < 0 ? "-" : "",
                    (unsigned)(disp < 0 ? -disp : disp), reg_name[insn >> 16 & 31]);
}

static int disasm_misc(char *buf, size_t size, uint32_t insn)
{
    unsigned code = insn & 0xffff;
    const char *name = FIND_CODE(misc_names, code), *b = reg_name[insn >> 16 & 31];

    if (!name) return -1;
    switch (code) {
    case 0x8000: case 0xa000: return snprintf(buf, size, "%-8s 0(%s)", name, b);
    case 0xe800: case 0xf800: case 0xfc00: return snprintf(buf, size, "%-8s (%s)", name, b);
    case 0xc000: case 0xe000: case 0xf000: return snprintf(buf, size, "%-8s %s", name, reg_name[insn >> 21 & 31]);
    }
    return snprintf(buf, size, "%s", name);
}

int axp_disasm(char *buf, size_t size, uint64_t pc, uint32_t insn)
{
    static const char jump_name[4][5] = { "jmp", "jsr", "ret", "jcr" };
    unsigned op = insn >> 26;
    const char *a = reg_name[insn >> 21 & 31], *name;
    int n = -1;

    if (op == 0x00) {
        name = FIND_CODE(pal_names, insn & 0x3ffffff);
        n = name ? snprintf(buf, size, "%-8s %s", "call_pal", name)
                 : snprintf(buf, size, "%-8s 0x%x", "call_pal", insn & 0x3ffffff);
    } else if ((op >= 0x08 && op < 0x10) || (op >= 0x20 && op < 0x30)) {
        n = disasm_mem(buf, size, insn);
    } else if ((op >= 0x10 && op < 0x14) || op == 0x1c) {
        n = disasm_int(buf, size, insn);
    } else if (op >= 0x14 && op < 0x18) {
        n = disasm_fp(buf, size, insn);
    } else if (op == 0x18) {
        n = disasm_misc(buf, size, insn);
    } else if (op == 0x1a) {
        n = snprintf(buf, size, "%-8s %s, (%s)", jump_name[insn >> 14 & 3], a, reg_name[insn >> 16 & 31]);
    } else if (op >= 0x30) {
        uint64_t target = pc + 4 + (uint64_t)((int64_t)(int32_t)(insn << 11) >> 11) * 4;
        int fp = op < 0x38 && op != 0x30 && op != 0x34;
        n = fp ? snprintf(buf, size, "%-8s f%u, 0x%llx", branch_name[op - 0x30], insn >> 21 & 31,
                          (unsigned long long)target)
               : snprintf(buf, size, "%-8s %s, 0x%llx", branch_name[op - 0x30], a, (unsigned long long)target);
    }
    return n >= 0 ? n : snprintf(buf, size, ".long    0x%08x", insn);
}
