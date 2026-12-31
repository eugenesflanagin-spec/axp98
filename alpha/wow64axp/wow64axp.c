/* axp98 - CPU module for Wine's WoW64: runs 32-bit Windows programs for DEC Alpha in a 64-bit x86 process
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * wow64.dll calls the BTCpu functions of this module. Everything above the CPU (ntdll, kernel32, user32 and so on)
 * is Wine's own code compiled for Alpha; only system calls and calls into Wine's Unix libraries leave the engine.
 * The interface and the use of the CPU area follow wow64cpu.dll of Wine, Copyright 2021 Alexandre Julliard (LGPL).
 *
 * Rules kept throughout this file:
 *  - No lock and no shared mutable state: every guest thread is a host thread with its own axp_cpu.
 *  - The CONTEXT in the CPU area of the thread is correct whenever InSimulation is 0. The registers are written there
 *    before every call and read back after it, because callbacks, exceptions and other threads replace them. While
 *    InSimulation is 1, only this thread uses that CONTEXT.
 *  - When another thread stops this one while InSimulation is 1, Wine only sets the doorbell. The loop looks at it,
 *    writes the registers into the CONTEXT and goes to the server, which lets it wait there.
 *  - 32-bit values are sign-extended in Alpha registers, addresses too.
 */
#include <stdarg.h>
#include <stddef.h>

#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winnt.h"
#include "winternl.h"
#include "wine/debug.h"

#include "axp.h"
#include "trapcodes.h"

WINE_DEFAULT_DEBUG_CHANNEL(axp);
WINE_DECLARE_DEBUG_CHANNEL(axpstep);

NTSTATUS WINAPI Wow64SystemServiceEx( UINT num, UINT *args );
NTSTATUS WINAPI Wow64RaiseException( int code, EXCEPTION_RECORD *rec );

typedef UINT64 unix_handle;
static NTSTATUS (WINAPI *unix_call_dispatcher)( unix_handle, unsigned int, void * );

C_ASSERT( sizeof(ALPHA_CONTEXT) == 0x230 );
C_ASSERT( offsetof( ALPHA_CONTEXT, IntV0 ) == 0x100 );
C_ASSERT( offsetof( ALPHA_CONTEXT, IntA0 ) == 0x100 + 8 * AXP_A0 );
C_ASSERT( offsetof( ALPHA_CONTEXT, IntRa ) == 0x100 + 8 * AXP_RA );
C_ASSERT( offsetof( ALPHA_CONTEXT, IntSp ) == 0x100 + 8 * AXP_SP );
C_ASSERT( offsetof( ALPHA_CONTEXT, Fpcr ) == 0x200 );
C_ASSERT( offsetof( ALPHA_CONTEXT, Fir ) == 0x210 );
C_ASSERT( offsetof( ALPHA_CONTEXT, ContextFlags ) == 0x21c );

enum { PAL_BPT = 0x80, PAL_CALLSYS = 0x83, PAL_GENTRAP = 0xaa };

#define GUEST_LIMIT 0x7fff0000  /* end of the addresses of a 32-bit program */
#define MAX_ARGS 18             /* the longest system call has 17 */
#define BRIDGE_SIZE 0x1000
#define BRIDGE_UNIX_CALL 0x10   /* offsets in the bridge page */
#define BRIDGE_SYSCALL 0x20

/* A page that is never executed: when the guest jumps there, the engine stops and we do the call. */
static BYTE *bridge;

#define RUN_INSNS 20000         /* instructions between two looks at the doorbell, about a tenth of a millisecond */

/* The TLS slot of WoW64 that points to the registers while this thread executes guest code, and is 0 otherwise */
#define RUNNING_CPU NtCurrentTeb()->TlsSlots[WOW64_TLS_MAX_NUMBER]

BOOL WINAPI DllMain( HINSTANCE inst, DWORD reason, void *reserved )
{
    if (reason == DLL_PROCESS_ATTACH) LdrDisableThreadCalloutsForDll( inst );
    return TRUE;
}

static inline TEB32 *get_teb32(void)
{
    return (TEB32 *)((char *)NtCurrentTeb() + NtCurrentTeb()->WowTebOffset);
}

static inline WOW64_CPURESERVED *get_cpu_area(void)
{
    return NtCurrentTeb()->TlsSlots[WOW64_TLS_CPURESERVED];
}

static inline ALPHA_CONTEXT *get_area_context( WOW64_CPURESERVED *area )
{
    const ULONG_PTR align = TYPE_ALIGNMENT( ALPHA_CONTEXT ) - 1;
    return (ALPHA_CONTEXT *)(((ULONG_PTR)(area + 1) + align) & ~align);
}

/* The fields for cooperative suspension. Wine has them for ARM64; for Alpha its ntdll puts them behind the CPU area. */
static inline volatile CHPE_V2_CPU_AREA_INFO *get_suspend_area(void)
{
    return NtCurrentTeb()->ChpeV2CpuAreaInfo;
}

/* another thread wants to stop this one */
static inline BOOL doorbell_rings( volatile CHPE_V2_CPU_AREA_INFO *info )
{
    return *(volatile ULONG *)info->SuspendDoorbell != 0;
}

static inline UINT64 sext( UINT value )
{
    return (INT64)(INT)value;
}

/* ---- registers <-> CONTEXT ----------------------------------------------------------------------------------- */

static void save_context( const axp_cpu *cpu, ALPHA_CONTEXT *ctx )
{
    memcpy( &ctx->FltF0, cpu->f, sizeof(cpu->f) );
    memcpy( &ctx->IntV0, cpu->r, sizeof(cpu->r) );
    ctx->Fpcr         = cpu->fpcr;
    ctx->SoftFpcr     = get_teb32()->FpSoftwareStatusRegister;
    ctx->Fir          = cpu->pc;
    ctx->Psr          = 3;  /* user mode, interrupts enabled (ARM F.2.1) */
    ctx->ContextFlags = CONTEXT_ALPHA_FULL;
}

static void load_context( axp_cpu *cpu, const ALPHA_CONTEXT *ctx )
{
    memcpy( cpu->f, &ctx->FltF0, sizeof(cpu->f) );
    memcpy( cpu->r, &ctx->IntV0, sizeof(cpu->r) );
    cpu->r[AXP_ZERO] = cpu->f[31] = 0;
    cpu->fpcr = ctx->Fpcr;
    cpu->pc   = ctx->Fir & ~3ull;
    cpu->lock_addr = 1;  /* a reservation doesn't survive a trap */
}

/* Which register belongs to which part is the same as in server/context_alpha.c of Wine 1.0, Copyright 2004 Vincent Béron. */
static void copy_context( ALPHA_CONTEXT *to, const ALPHA_CONTEXT *from, ULONG flags )
{
    flags &= ~CONTEXT_ALPHA;
    if (flags & CONTEXT_ALPHA_FLOATING_POINT)
    {
        memcpy( &to->FltF0, &from->FltF0, 32 * sizeof(ULONGLONG) );
        to->Fpcr     = from->Fpcr;
        to->SoftFpcr = from->SoftFpcr;
    }
    if (flags & CONTEXT_ALPHA_INTEGER)
    {
        const ULONGLONG ra = to->IntRa, gp = to->IntGp, sp = to->IntSp;

        memcpy( &to->IntV0, &from->IntV0, 32 * sizeof(ULONGLONG) );
        to->IntRa = ra;
        to->IntGp = gp;
        to->IntSp = sp;
    }
    if (flags & CONTEXT_ALPHA_CONTROL)
    {
        to->IntRa = from->IntRa;
        to->IntGp = from->IntGp;
        to->IntSp = from->IntSp;
        to->Fir   = from->Fir;
        to->Psr   = from->Psr;
    }
}

/* ---- exceptions ---------------------------------------------------------------------------------------------- */

/* The registers are in the CONTEXT already */
static void raise_exception( NTSTATUS code, UINT64 addr, UINT count, const ULONG_PTR *info )
{
    EXCEPTION_RECORD rec;
    UINT i;

    memset( &rec, 0, sizeof(rec) );
    rec.ExceptionCode    = code;
    rec.ExceptionAddress = (void *)addr;
    rec.NumberParameters = count;
    for (i = 0; i < count; i++) rec.ExceptionInformation[i] = info[i];

    TRACE( "code %08x pc %08x\n", (UINT)code, (UINT)addr );
    Wow64RaiseException( -1, &rec );
}

/* gentrap: compilers use it for errors that they find themselves, a0 is the reason */
static void raise_gentrap( const axp_cpu *cpu )
{
    const NTSTATUS code = gentrap_status( cpu->r[AXP_A0] );
    ULONG_PTR info = (UINT)cpu->r[AXP_A0];

    raise_exception( code, cpu->pc - 4, code == STATUS_INSTRUCTION_MISALIGNMENT, &info );
}

static void raise_arithmetic( const axp_cpu *cpu, UINT insn )
{
    uint32_t int_mask, fp_mask;
    ULONG_PTR info[3];

    axp_trap_registers( insn, &int_mask, &fp_mask );
    info[0] = fp_mask;
    info[1] = int_mask;
    info[2] = cpu->exc_summary;
    raise_exception( arithmetic_status( cpu->exc_summary ), cpu->pc, 3, info );
}

/* The address that a load or store instruction uses. Returns FALSE for other instructions. */
static BOOL get_access( const axp_cpu *cpu, UINT insn, UINT64 *addr, UINT *size, BOOL *write )
{
    const UINT op = insn >> 26;

    /* 0x20 to 0x2f: F, G, S, T formats, then L, Q, L locked, Q locked, first the loads and then the stores */
    *size = op == 0x0a || op == 0x0e ? 1 : op == 0x0c || op == 0x0d ? 2 : op >= 0x20 && !(op & 1) ? 4 : 8;
    *addr = cpu->r[insn >> 16 & 31] + (INT64)(SHORT)insn;
    switch (op)
    {
    case 0x0b: case 0x0f: *addr &= ~7ull; break;  /* LDQ_U, STQ_U */
    case 0x0a: case 0x0c: case 0x0d: case 0x0e: break;  /* LDBU, LDWU, STW, STB */
    default: if (op < 0x20) return FALSE; break;
    }
    *write = (op >= 0x0d && op <= 0x0f) || (op >= 0x24 && op <= 0x27) || (op >= 0x2c && op <= 0x2f);
    return op < 0x30;
}

/* ---- calls out of the guest ---------------------------------------------------------------------------------- */

/* Store the result of a call into Wine */
static void finish_call( WOW64_CPURESERVED *area, ALPHA_CONTEXT *ctx, NTSTATUS status )
{
    /* When a complete context was set (NtContinue), Wine returns its v0, cut to 32 bits. Keep all 64 bits then. */
    if (!(area->Flags & WOW64_CPURESERVED_FLAG_RESET_STATE) || (UINT)ctx->IntV0 != (UINT)status)
        ctx->IntV0 = sext( status );
}

/* System call numbers belong to one version of Windows. Those of Wine are meant only when the instruction is in a
 * library of Wine. The two libraries with system calls are never unloaded, so their addresses can be kept. */
static BOOL is_wine_code( UINT64 pc )
{
    static const char signature[] = "Wine builtin DLL";
    static UINT64 modules[4];  /* start in the upper half, end in the lower half */
    MEMORY_BASIC_INFORMATION info;
    const IMAGE_DOS_HEADER *dos;
    const IMAGE_NT_HEADERS32 *nt;
    UINT64 range;
    UINT i;

    for (i = 0; i < ARRAY_SIZE(modules); i++)
    {
        range = __atomic_load_n( &modules[i], __ATOMIC_RELAXED );
        if (pc >= range >> 32 && pc < (UINT)range) return TRUE;
    }
    if (NtQueryVirtualMemory( GetCurrentProcess(), (void *)pc, MemoryBasicInformation, &info, sizeof(info), NULL ))
        return FALSE;
    if (info.Type != MEM_IMAGE) return FALSE;
    dos = info.AllocationBase;
    if (dos->e_lfanew < sizeof(*dos) + sizeof(signature) || dos->e_lfanew > 0xc00) return FALSE;
    if (memcmp( dos + 1, signature, sizeof(signature) )) return FALSE;
    nt = (const IMAGE_NT_HEADERS32 *)((const char *)dos + dos->e_lfanew);
    range = (UINT64)(ULONG_PTR)dos << 32 | ((UINT)(ULONG_PTR)dos + nt->OptionalHeader.SizeOfImage);
    for (i = 0; i < ARRAY_SIZE(modules); i++)
    {
        UINT64 expected = 0;
        if (__atomic_compare_exchange_n( &modules[i], &expected, range, FALSE, __ATOMIC_RELAXED, __ATOMIC_RELAXED ))
            break;
    }
    return TRUE;
}

/* cpu is still as it was at the instruction, in the CONTEXT pc is the return address already */
static void system_call( const axp_cpu *cpu, WOW64_CPURESERVED *area, ALPHA_CONTEXT *ctx )
{
    UINT args[MAX_ARGS], i, num = cpu->r[AXP_V0];
    const UINT64 sp = cpu->r[AXP_SP];
    const UINT64 stack_end = get_teb32()->Tib.StackBase;
    NTSTATUS status;

    if (!is_wine_code( cpu->pc - 4 ))
    {
        ERR( "system call %04x at %08x is not from a library of Wine\n", num, (UINT)cpu->pc - 4 );
        ctx->IntV0 = sext( STATUS_INVALID_SYSTEM_SERVICE );
        return;
    }

    /* 6 arguments in registers, then slots of 8 bytes on the stack */
    for (i = 0; i < 6; i++) args[i] = cpu->r[AXP_A0 + i];
    for ( ; i < MAX_ARGS; i++)
    {
        const UINT64 slot = sp + (i - 6) * 8;
        args[i] = (sp < stack_end && slot + 8 > stack_end) ? 0 : *(const UINT *)slot;
    }

    TRACE( "syscall %04x (%08x,%08x,%08x,%08x,%08x,%08x,%08x,%08x) ret=%08x\n", num, args[0], args[1], args[2],
           args[3], args[4], args[5], args[6], args[7], (UINT)cpu->r[AXP_RA] );

    status = Wow64SystemServiceEx( num, args );
    finish_call( area, ctx, status );

    TRACE( "syscall %04x = %08x pc=%08x\n", num, (UINT)status, (UINT)ctx->Fir );
}

static void unix_call( const axp_cpu *cpu, WOW64_CPURESERVED *area, ALPHA_CONTEXT *ctx )
{
    const unix_handle handle = cpu->r[AXP_A0];
    const UINT code = cpu->r[AXP_A0 + 1];
    void *params = ULongToPtr( cpu->r[AXP_A0 + 2] );
    NTSTATUS status;

    TRACE( "unix call %#llx %u (%p) ret=%08x\n", handle, code, params, (UINT)cpu->r[AXP_RA] );

    status = unix_call_dispatcher( handle, code, params );
    finish_call( area, ctx, status );

    TRACE( "unix call %#llx %u = %08x\n", handle, code, (UINT)status );
}

/* Let the thread wait in the server until it may go on. NtContinue is where Wine looks for a stop that was asked for.
 * It comes back behind RtlCaptureContext, and then the doorbell is silent. */
static void __attribute__((noinline)) answer_doorbell( volatile CHPE_V2_CPU_AREA_INFO *info )
{
    CONTEXT context;

    RtlCaptureContext( &context );
    if (doorbell_rings( info )) NtContinue( &context, FALSE );
}

static void trace_step( const axp_cpu *cpu )
{
    char buffer[128];

    axp_disasm( buffer, sizeof(buffer), cpu->pc, *(const UINT *)cpu->pc );
    TRACE_(axpstep)( "%08x: %-32s v0=%llx a0=%llx a1=%llx ra=%llx sp=%llx\n", (UINT)cpu->pc, buffer, cpu->r[AXP_V0],
                     cpu->r[AXP_A0], cpu->r[AXP_A0 + 1], cpu->r[AXP_RA], cpu->r[AXP_SP] );
}

/* ---- the interface of wow64.dll ------------------------------------------------------------------------------ */

/**********************************************************************
 *           BTCpuProcessInit  (wow64axp.@)
 */
NTSTATUS WINAPI BTCpuProcessInit(void)
{
    UNICODE_STRING str = RTL_CONSTANT_STRING( L"ntdll.dll" );
    SIZE_T size = BRIDGE_SIZE;
    void **dispatcher, *addr = NULL;
    HMODULE module;
    NTSTATUS status;

    LdrGetDllHandle( NULL, 0, &str, &module );
    if (!(dispatcher = RtlFindExportedRoutineByName( module, "__wine_unix_call_dispatcher" )))
    {
        ERR( "ntdll has no __wine_unix_call_dispatcher, this is another version of Wine\n" );
        return STATUS_ENTRYPOINT_NOT_FOUND;
    }
    unix_call_dispatcher = *dispatcher;

    /* from the top, to leave the low addresses to programs */
    if ((status = NtAllocateVirtualMemory( GetCurrentProcess(), &addr, 0x7fffffff, &size,
                                           MEM_RESERVE | MEM_COMMIT | MEM_TOP_DOWN, PAGE_READONLY )))
    {
        ERR( "no memory for the bridge page, status %08x\n", (UINT)status );
        return status;
    }
    bridge = addr;
    TRACE( "bridge page %p\n", bridge );
    return STATUS_SUCCESS;
}


/**********************************************************************
 *           BTCpuGetBopCode  (wow64axp.@)
 */
void * WINAPI BTCpuGetBopCode(void)
{
    return bridge + BRIDGE_SYSCALL;
}


/**********************************************************************
 *           __wine_get_unix_opcode  (wow64axp.@)
 */
void * WINAPI __wine_get_unix_opcode(void)
{
    return bridge + BRIDGE_UNIX_CALL;
}


/**********************************************************************
 *           BTCpuIsProcessorFeaturePresent  (wow64axp.@)
 */
BOOLEAN WINAPI BTCpuIsProcessorFeaturePresent( UINT feature )
{
    switch (feature)
    {
    case PF_ALPHA_BYTE_INSTRUCTIONS:
    case PF_NX_ENABLED:
        return TRUE;
    default:
        return FALSE;
    }
}


/**********************************************************************
 *           BTCpuUpdateProcessorInformation  (wow64axp.@)
 */
void WINAPI BTCpuUpdateProcessorInformation( SYSTEM_CPU_INFORMATION *info )
{
    info->ProcessorArchitecture = PROCESSOR_ARCHITECTURE_ALPHA;
    info->ProcessorLevel        = 21164;
    info->ProcessorRevision     = 0x0100;
    info->ProcessorFeatureBits  = 0;
}


/**********************************************************************
 *           BTCpuGetContext  (wow64axp.@)
 */
NTSTATUS WINAPI BTCpuGetContext( HANDLE thread, HANDLE process, void *unknown, ALPHA_CONTEXT *ctx )
{
    if (thread != GetCurrentThread())
        return NtQueryInformationThread( thread, ThreadWow64Context, ctx, sizeof(*ctx), NULL );
    copy_context( ctx, get_area_context( get_cpu_area() ), ctx->ContextFlags );
    return STATUS_SUCCESS;
}


/**********************************************************************
 *           BTCpuSetContext  (wow64axp.@)
 */
NTSTATUS WINAPI BTCpuSetContext( HANDLE thread, HANDLE process, void *unknown, ALPHA_CONTEXT *ctx )
{
    WOW64_CPURESERVED *area = get_cpu_area();

    if (thread != GetCurrentThread())
        return NtSetInformationThread( thread, ThreadWow64Context, ctx, sizeof(*ctx) );
    copy_context( get_area_context( area ), ctx, ctx->ContextFlags );
    area->Flags |= WOW64_CPURESERVED_FLAG_RESET_STATE;
    return STATUS_SUCCESS;
}


/**********************************************************************
 *           BTCpuResetToConsistentState  (wow64axp.@)
 *
 * Called for every exception in the process. If the engine was running guest code, it is an exception of the guest.
 */
NTSTATUS WINAPI BTCpuResetToConsistentState( EXCEPTION_POINTERS *ptrs )
{
    EXCEPTION_RECORD *rec = ptrs->ExceptionRecord;
    axp_cpu *cpu = RUNNING_CPU;
    ALPHA_CONTEXT *ctx;

    if (!cpu) return STATUS_SUCCESS;  /* in a system call or in Wine itself */
    RUNNING_CPU = NULL;

    if ((rec->ExceptionCode == STATUS_ACCESS_VIOLATION || rec->ExceptionCode == STATUS_GUARD_PAGE_VIOLATION ||
         rec->ExceptionCode == STATUS_IN_PAGE_ERROR) && rec->NumberParameters >= 2)
    {
        const UINT64 host_addr = rec->ExceptionInformation[1];
        UINT64 addr = cpu->pc;
        UINT size;
        BOOL write = FALSE;

        if (host_addr < cpu->pc || host_addr >= cpu->pc + 4)  /* not the instruction itself */
        {
            const UINT insn = *(const UINT *)cpu->pc;

            /* the processor does not name an address that is outside of its 47 bits */
            if (!get_access( cpu, insn, &addr, &size, &write ) ||
                (host_addr - (addr & ~15ull) >= 24 && host_addr != ~0ull))
            {
                ERR( "defect in the CPU engine: exception %08x for %p at pc %08x, instruction %08x, address %p\n",
                     (UINT)rec->ExceptionCode, (void *)host_addr, (UINT)cpu->pc, insn, (void *)addr );
                NtTerminateProcess( GetCurrentProcess(), STATUS_INTERNAL_ERROR );
            }
            /* The access begins in a good page and ends in a missing one: name the missing one, so that a handler which
             * makes the named page available can continue. */
            if (host_addr - addr < size) addr = host_addr;
        }
        rec->ExceptionInformation[0] = write;
        rec->ExceptionInformation[1] = (UINT)addr;
    }
    rec->ExceptionAddress = (void *)cpu->pc;
    TRACE( "exception %08x pc %08x\n", (UINT)rec->ExceptionCode, (UINT)cpu->pc );

    ctx = get_area_context( get_cpu_area() );
    save_context( cpu, ctx );
    get_suspend_area()->InSimulation = 0;
    return STATUS_SUCCESS;
}


/**********************************************************************
 *           BTCpuSimulate  (wow64axp.@)
 *
 * Run guest code. It is left only through longjmp or an exception; wow64.dll then calls it again if needed.
 */
void WINAPI BTCpuSimulate(void)
{
    WOW64_CPURESERVED *area = get_cpu_area();
    ALPHA_CONTEXT *ctx = get_area_context( area );
    volatile CHPE_V2_CPU_AREA_INFO *info = get_suspend_area();
    axp_run_params params;
    axp_cpu cpu;
    uint32_t insn = 0;
    axp_stop reason;

    params.stop_lo   = (ULONG_PTR)bridge;
    params.stop_hi   = params.stop_lo + BRIDGE_SIZE;
    params.max_insns = TRACE_ON(axpstep) ? 1 : RUN_INSNS;
    params.flags     = 0;
    params.addr_limit = GUEST_LIMIT;

    axp_init( &cpu, 1 /* EV5 */, AXP_FEAT_BWX );
    cpu.teb = sext( PtrToUlong( get_teb32() ));

    for (;;)
    {
        BOOL is_call = FALSE;
        UINT64 call_pc = 0;

        info->InSimulation = 1;
        if (doorbell_rings( info ))
        {
            info->InSimulation = 0;
            answer_doorbell( info );
            continue;
        }
        area->Flags &= ~WOW64_CPURESERVED_FLAG_RESET_STATE;
        load_context( &cpu, ctx );

        RUNNING_CPU = &cpu;
        for (;;)
        {
            if (TRACE_ON(axpstep)) trace_step( &cpu );
            reason = axp_run( &cpu, &params, &insn );
            if (reason == AXP_STOP_LIMIT)
            {
                if (!doorbell_rings( info )) continue;
            }
            else if (reason == AXP_STOP_ARITH)
            {
                /* the result is in the register already, so the instruction must not run again */
                cpu.pc += 4;
                if (!axp_nt_trap_wanted( cpu.exc_summary, get_teb32()->FpSoftwareStatusRegister )) continue;
            }
            break;
        }
        RUNNING_CPU = NULL;

        /* the pc that others see */
        if (reason == AXP_STOP_PAL)
        {
            if (insn == PAL_CALLSYS)
            {
                is_call = TRUE;
                call_pc = cpu.pc - 4;
            }
            else if (insn != PAL_GENTRAP) cpu.pc -= 4;
        }
        else if (reason == AXP_STOP_ADDRESS && cpu.pc == (ULONG_PTR)bridge + BRIDGE_UNIX_CALL)
        {
            is_call = TRUE;
            call_pc = cpu.pc;
        }
        save_context( &cpu, ctx );
        if (is_call) ctx->Fir = cpu.r[AXP_RA] & ~3ull;
        info->InSimulation = 0;

        /* The call can wait for a long time, so look again. It has not begun, therefore it is simply done later. If the
         * mark is set, the signal handler of Wine has just answered in our place, and the call has its turn. */
        if (is_call && doorbell_rings( info ))
        {
            info->InSimulation = 1;  /* now the CONTEXT belongs to us */
            if (!(area->Flags & WOW64_CPURESERVED_FLAG_RESET_STATE))
            {
                ctx->Fir = call_pc;
                info->InSimulation = 0;
                answer_doorbell( info );
                continue;
            }
            info->InSimulation = 0;
        }

        switch (reason)
        {
        case AXP_STOP_LIMIT:
            break;

        case AXP_STOP_ADDRESS:
            if (is_call) unix_call( &cpu, area, ctx );
            else raise_exception( STATUS_ILLEGAL_INSTRUCTION, cpu.pc, 0, NULL );
            break;

        case AXP_STOP_PAL:
            switch (insn)
            {
            case PAL_CALLSYS:
                system_call( &cpu, area, ctx );
                break;
            case PAL_BPT:
            {
                ULONG_PTR param = 0;
                raise_exception( STATUS_BREAKPOINT, cpu.pc, 1, &param );
                break;
            }
            case PAL_GENTRAP:
                raise_gentrap( &cpu );
                break;
            default:
                raise_exception( STATUS_ILLEGAL_INSTRUCTION, cpu.pc, 0, NULL );
                break;
            }
            break;

        case AXP_STOP_ARITH:
            raise_arithmetic( &cpu, insn );
            break;

        case AXP_STOP_UNALIGNED:
        {
            ULONG_PTR param[3];
            param[0] = insn >> 26;
            param[1] = insn >> 21 & 31;
            param[2] = (UINT)(cpu.r[insn >> 16 & 31] + (SHORT)insn);
            raise_exception( STATUS_DATATYPE_MISALIGNMENT, cpu.pc, 3, param );
            break;
        }

        case AXP_STOP_FAULT:
        {
            /* 0 = read, 1 = write (winnt.h); an execution counts as a read. The address is cut to 32 bits. */
            UINT64 addr = cpu.pc;
            UINT size;
            BOOL write = FALSE;
            ULONG_PTR param[2];

            if (insn) get_access( &cpu, insn, &addr, &size, &write );
            param[0] = write;
            param[1] = (UINT)addr;
            raise_exception( STATUS_ACCESS_VIOLATION, cpu.pc, 2, param );
            break;
        }

        case AXP_STOP_ILLEGAL:
        default:
            WARN( "illegal instruction %08x at %08x\n", insn, (UINT)cpu.pc );
            raise_exception( STATUS_ILLEGAL_INSTRUCTION, cpu.pc, 0, NULL );
            break;
        }
    }
}
