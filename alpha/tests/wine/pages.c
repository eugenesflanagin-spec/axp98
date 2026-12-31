/*
 * Test of the page size: 8 KB, as on every Alpha machine. Private memory is committed, protected and freed in such
 * units. Images keep units of 4 KB, because their sections can be that close together.
 *
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winbase.h"
#include "winternl.h"
#include "psapi.h"
#include "wine/exception.h"

static int ran, bad;
#define OK(cond, ...) do { ran++; if (!(cond)) { bad++; printf( "line %d: ", __LINE__ ); printf( __VA_ARGS__ ); printf( "\n" ); } } while (0)

static MEMORY_BASIC_INFORMATION info;
static int is_state( const void *addr, DWORD state, DWORD protect )
{
    if (!VirtualQuery( addr, &info, sizeof(info) )) return 0;
    return info.State == state && (state != MEM_COMMIT || info.Protect == protect);
}
#define STATE(addr, state, protect) OK( is_state( addr, state, protect ), "%p: state %lx protect %lx", addr, info.State, info.Protect )

static int can_read( const char *addr )
{
    int ret = 1;
    __TRY { *(volatile const char *)addr; } __EXCEPT_ALL { ret = 0; } __ENDTRY
    return ret;
}

static void test_private( void )
{
    DWORD old;
    char *p, *q;

    p = VirtualAlloc( NULL, 1, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE );
    STATE( p, MEM_COMMIT, PAGE_READWRITE );
    OK( info.RegionSize == 0x2000, "size %lx", info.RegionSize );
    p[0x1fff] = 1;
    VirtualFree( p, 0, MEM_RELEASE );

    p = VirtualAlloc( NULL, 0x10000, MEM_RESERVE, PAGE_NOACCESS );
    q = VirtualAlloc( p + 0x3000, 1, MEM_COMMIT, PAGE_READWRITE );    /* in the upper half of a page */
    OK( q == p + 0x2000, "%p, base %p", q, p );
    STATE( p + 0x1000, MEM_RESERVE, 0 );
    STATE( p + 0x2000, MEM_COMMIT, PAGE_READWRITE );
    OK( info.RegionSize == 0x2000, "size %lx", info.RegionSize );
    STATE( p + 0x4000, MEM_RESERVE, 0 );
    q = VirtualAlloc( p + 0x5fff, 2, MEM_COMMIT, PAGE_READWRITE );    /* over a border */
    OK( q == p + 0x4000, "%p, base %p", q, p );
    STATE( p + 0x2000, MEM_COMMIT, PAGE_READWRITE );
    OK( info.RegionSize == 0x6000, "size %lx", info.RegionSize );

    OK( VirtualProtect( p + 0x5000, 1, PAGE_READONLY, &old ) && old == PAGE_READWRITE, "old %lx, error %ld", old, GetLastError() );
    STATE( p + 0x3000, MEM_COMMIT, PAGE_READWRITE );
    STATE( p + 0x4000, MEM_COMMIT, PAGE_READONLY );
    OK( info.RegionSize == 0x2000, "size %lx", info.RegionSize );
    STATE( p + 0x6000, MEM_COMMIT, PAGE_READWRITE );
    OK( !VirtualProtect( p + 0x7000, 0x1001, PAGE_READONLY, &old ), "a part of it is not committed" );
    STATE( p + 0x6000, MEM_COMMIT, PAGE_READWRITE );

    OK( VirtualProtect( p + 0x3000, 0x1000, PAGE_READWRITE | PAGE_GUARD, &old ), "error %ld", GetLastError() );
    OK( !can_read( p + 0x2000 ), "no guard page" );
    OK( can_read( p + 0x2000 ), "guard page is still there" );
    OK( can_read( p + 0x3000 ), "guard page is still there in the upper half" );

    p[0x6000] = p[0x7000] = 77;
    OK( VirtualAlloc( p + 0x6000, 0x1000, MEM_RESET, PAGE_READWRITE ) != NULL, "error %ld", GetLastError() );
    OK( p[0x7000] == 77, "MEM_RESET took the contents of the memory behind it" );

    OK( VirtualFree( p + 0x5000, 1, MEM_DECOMMIT ), "error %ld", GetLastError() );
    STATE( p + 0x4000, MEM_RESERVE, 0 );
    OK( info.RegionSize == 0x2000, "size %lx", info.RegionSize );
    STATE( p + 0x6000, MEM_COMMIT, PAGE_READWRITE );
    OK( VirtualFree( p, 0, MEM_RELEASE ), "error %ld", GetLastError() );
    STATE( p, MEM_FREE, 0 );
}

/* a library whose two sections have 4 KB each */
static void test_image( void )
{
    static BYTE file[0x600];
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)file;
    IMAGE_NT_HEADERS32 *nt = (IMAGE_NT_HEADERS32 *)(dos + 1);
    IMAGE_SECTION_HEADER *sec = (IMAGE_SECTION_HEADER *)(nt + 1);
    char name[MAX_PATH], *module;
    DWORD count, old;
    HANDLE handle;

    dos->e_magic = IMAGE_DOS_SIGNATURE;
    dos->e_lfanew = sizeof(*dos);
    nt->Signature = IMAGE_NT_SIGNATURE;
    nt->FileHeader.Machine = IMAGE_FILE_MACHINE_ALPHA;
    nt->FileHeader.NumberOfSections = 2;
    nt->FileHeader.SizeOfOptionalHeader = sizeof(nt->OptionalHeader);
    nt->FileHeader.Characteristics = IMAGE_FILE_EXECUTABLE_IMAGE | IMAGE_FILE_32BIT_MACHINE | IMAGE_FILE_DLL;
    nt->OptionalHeader.Magic = IMAGE_NT_OPTIONAL_HDR32_MAGIC;
    nt->OptionalHeader.ImageBase = 0x12340000;
    nt->OptionalHeader.SectionAlignment = 0x1000;
    nt->OptionalHeader.FileAlignment = 0x200;
    nt->OptionalHeader.MajorOperatingSystemVersion = nt->OptionalHeader.MajorSubsystemVersion = 4;
    nt->OptionalHeader.SizeOfImage = 0x3000;
    nt->OptionalHeader.SizeOfHeaders = 0x200;
    nt->OptionalHeader.Subsystem = IMAGE_SUBSYSTEM_WINDOWS_GUI;
    nt->OptionalHeader.NumberOfRvaAndSizes = IMAGE_NUMBEROF_DIRECTORY_ENTRIES;
    memcpy( sec[0].Name, ".one", 5 );
    sec[0].Misc.VirtualSize = sec[1].Misc.VirtualSize = 0x1000;
    sec[0].SizeOfRawData = sec[1].SizeOfRawData = 0x200;
    sec[0].VirtualAddress = 0x1000;
    sec[0].PointerToRawData = 0x200;
    sec[0].Characteristics = IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_READ;
    memcpy( sec[1].Name, ".two", 5 );
    sec[1].VirtualAddress = 0x2000;
    sec[1].PointerToRawData = 0x400;
    sec[1].Characteristics = IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_READ;

    GetTempPathA( sizeof(name) - 16, name );
    strcat( name, "axppages.dll" );
    handle = CreateFileA( name, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, 0 );
    WriteFile( handle, file, sizeof(file), &count, NULL );
    CloseHandle( handle );
    module = (char *)LoadLibraryExA( name, 0, DONT_RESOLVE_DLL_REFERENCES );
    OK( module != NULL, "error %ld", GetLastError() );
    if (module)
    {
        OK( VirtualProtect( module + 0x2000, 1, PAGE_EXECUTE_READ, &old ), "error %ld", GetLastError() );
        STATE( module + 0x2000, MEM_COMMIT, PAGE_EXECUTE_READ );
        OK( VirtualProtect( module + 0x1000, 1, PAGE_NOACCESS, &old ), "error %ld", GetLastError() );
        STATE( module, MEM_COMMIT, PAGE_READONLY );
        STATE( module + 0x1000, MEM_COMMIT, PAGE_NOACCESS );
        STATE( module + 0x2000, MEM_COMMIT, PAGE_EXECUTE_READ );
        FreeLibrary( (HMODULE)module );
    }
    DeleteFileA( name );
}

static void *main_fiber;
static DWORD fiber_limit, fiber_bottom;
static void CALLBACK fiber( void *arg )
{
    fiber_limit  = (DWORD)NtCurrentTeb()->Tib.StackLimit;
    fiber_bottom = (DWORD)NtCurrentTeb()->DeallocationStack;
    SwitchToFiber( main_fiber );
}

static void test_values( void )
{
    PERFORMANCE_INFORMATION perf = { sizeof(perf) };
    MEMORYSTATUS status = { sizeof(status) };
    SYSTEM_INFO si;
    double phys;
    void *f;

    GetSystemInfo( &si );
    OK( si.dwPageSize == 0x2000, "page size %lx", si.dwPageSize );
    OK( si.dwAllocationGranularity == 0x10000, "granularity %lx", si.dwAllocationGranularity );
    GlobalMemoryStatus( &status );
    OK( K32GetPerformanceInfo( &perf, sizeof(perf) ), "error %ld", GetLastError() );
    OK( perf.PageSize == 0x2000, "page size %lx", perf.PageSize );
    phys = (double)perf.PhysicalTotal * perf.PageSize / (1024 * 1024);
    printf( "memory: %d MB, free %d MB, GlobalMemoryStatus %d MB\n", (int)phys,
            (int)((double)perf.PhysicalAvailable * perf.PageSize / (1024 * 1024)), (int)(status.dwTotalPhys >> 20) );
    OK( phys < 4096 ? (int)phys == (int)(status.dwTotalPhys >> 20) : status.dwTotalPhys > 0x70000000, "%d MB", (int)phys );
    OK( perf.PhysicalAvailable <= perf.PhysicalTotal, "free" );

    main_fiber = ConvertThreadToFiber( NULL );
    f = CreateFiber( 0, fiber, NULL );
    SwitchToFiber( f );
    OK( fiber_limit == fiber_bottom + 0x4000, "stack of a fiber: limit %lx, bottom %lx", fiber_limit, fiber_bottom );
    STATE( (void *)fiber_bottom, MEM_RESERVE, 0 );
    STATE( (char *)fiber_bottom + 0x2000, MEM_COMMIT, PAGE_READWRITE | PAGE_GUARD );
    OK( info.RegionSize == 0x2000, "size %lx", info.RegionSize );
    DeleteFiber( f );
}

int main( int argc, char *argv[] )
{
    test_values();
    test_private();
    test_image();
    printf( "pages: %d of %d passed\n", ran - bad, ran );
    return bad != 0;
}
