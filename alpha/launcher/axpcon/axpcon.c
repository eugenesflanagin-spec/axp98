/* axp98 - helper of the launcher inside Wine: starts one program and tells how it ended
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 *
 * Linux passes on only the low 8 bits of an exit code, so the launcher could not tell a crash (C0000005) from a
 * program that ends with 5. This helper sees all 32 bits. It also gives a text program that was started by a
 * double-click a console window, and keeps that window open until a key is pressed.
 *
 *   axpcon.exe OPTIONS -- "D:\PROGRAM.EXE" ARGUMENTS
 *   axpwin.exe OPTIONS -- "D:\PROGRAM.EXE" ARGUMENTS
 *
 * Both are made from this file. axpcon.exe is a console program and uses the terminal that is there, axpwin.exe is
 * a window program and touches no terminal.
 *
 *   /result FILE   write to FILE: "run 1" when the program has started, later "exit XXXXXXXX" (its code in
 *                  hexadecimal), or "error N" when Windows could not start it
 *   /dir FOLDER    folder in which the program starts
 *   /cpus N        let the program use only N processors
 *   /drives FILE   tell Wine about new drive letters. FILE holds, for each one, the letter and the Linux path of its
 *                  folder, ended by a zero byte. It is deleted after reading.
 *   /line FILE     take the command line of the program from FILE and not from behind "--". It is UTF-16 without a
 *                  mark at its begin, and is deleted after reading. Shortcuts and uninstallers have command lines in
 *                  which every quotation mark counts.
 *   /window TEXT   open a console window; show TEXT at the end, with the code for %s, and wait for a key
 *   /desktop       start Wine's desktop process here and not as a child of the program
 *
 * After the result is written, the helper stays until all processes that the program has started have ended. An
 * installer often goes on in a second program, and that one still needs the drive letter which the launcher gave.
 *
 * It uses no C library. How to give a child process a new console window (clear the standard handles before
 * AllocConsole) was learned from wineconsole of Wine, Copyright 2001, 2002 Eric Pouech; no code was taken. The
 * request to the drive manager is the one that Wine declares in include/ddk/mountmgr.h.
 */
#include <windows.h>
#include <winioctl.h>

#define MAX_TEXT 1024

static WCHAR result_file[MAX_PATH], folder[MAX_PATH], end_text[MAX_TEXT], program[MAX_TEXT], option[MAX_TEXT];

static int equal( const WCHAR *a, const WCHAR *b )
{
    while (*a && *a == *b) a++, b++;
    return *a == *b;
}

/* Take the next word from a command line, by the rules of Windows for quotes and backslashes. */
static BOOL next_word( const WCHAR **line, WCHAR *word, unsigned int size )
{
    const WCHAR *p = *line;
    unsigned int used = 0, slashes, i;
    BOOL quoted = FALSE;

    while (*p == ' ' || *p == '\t') p++;
    if (!*p) return FALSE;
    while (*p && (quoted || (*p != ' ' && *p != '\t')))
    {
        for (slashes = 0; *p == '\\'; p++) slashes++;
        if (*p == '"')
        {
            for (i = 0; i < slashes / 2; i++) if (used < size - 1) word[used++] = '\\';
            if (slashes % 2)
            {
                if (used < size - 1) word[used++] = '"';
            }
            else quoted = !quoted;
            p++;
        }
        else
        {
            for (i = 0; i < slashes; i++) if (used < size - 1) word[used++] = '\\';
            if (!slashes)
            {
                if (used < size - 1) word[used++] = *p;
                p++;
            }
        }
    }
    word[used] = 0;
    *line = p;
    return TRUE;
}

static void write_result( const char *word, DWORD value, unsigned int base )
{
    char line[32], digits[12];
    unsigned int used = 0, count = 0;
    DWORD done;
    HANDLE file;

    if (!result_file[0]) return;
    while (*word) line[used++] = *word++;
    line[used++] = ' ';
    do
    {
        digits[count++] = "0123456789ABCDEF"[value % base];
        value /= base;
    } while (value || (base == 16 && count < 8));
    while (count) line[used++] = digits[--count];
    line[used++] = '\n';

    file = CreateFileW( result_file, GENERIC_WRITE, FILE_SHARE_READ, NULL, OPEN_ALWAYS, 0, NULL );
    if (file == INVALID_HANDLE_VALUE) return;
    WriteFile( file, line, used, &done, NULL );
    CloseHandle( file );
}

static BOOL open_window(void)
{
    FreeConsole();
    /* only empty handles are replaced by those of the new console */
    SetStdHandle( STD_INPUT_HANDLE, NULL );
    SetStdHandle( STD_OUTPUT_HANDLE, NULL );
    SetStdHandle( STD_ERROR_HANDLE, NULL );
    return AllocConsole();
}

/* Wine looks for drive letters only when it starts. A letter that comes later works, but programs that ask for a list
 * of drives do not find it until the drive manager knows it. */
static void announce_drives( const WCHAR *name )
{
    struct drive_request
    {
        ULONG size, type, fs_type;
        DWORD serial;
        ULONGLONG device;
        WCHAR letter;
        USHORT mount_point_offset, device_offset, label_offset;
    } *request;
    static char list[16384], buffer[sizeof(*request) + 4200];
    const DWORD define_drive = CTL_CODE( 'm', 32, METHOD_BUFFERED, FILE_READ_ACCESS | FILE_WRITE_ACCESS );
    unsigned int i, used;
    DWORD size = 0, done;
    HANDLE file, manager;

    file = CreateFileW( name, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL );
    if (file == INVALID_HANDLE_VALUE) return;
    if (!ReadFile( file, list, sizeof(list), &size, NULL )) size = 0;
    CloseHandle( file );
    DeleteFileW( name );

    manager = CreateFileW( L"\\\\.\\MountPointManager", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                           NULL, OPEN_EXISTING, 0, NULL );
    if (manager == INVALID_HANDLE_VALUE) return;
    request = (struct drive_request *)buffer;
    for (i = 0; i < size; i++)
    {
        SecureZeroMemory( buffer, sizeof(buffer) );
        request->letter = list[i++];
        for (used = sizeof(*request); i < size && list[i]; i++) if (used < sizeof(buffer) - 1) buffer[used++] = list[i];
        if (i == size || used == sizeof(buffer) - 1) break;  /* cut off */
        if (request->letter < 'd' || request->letter > 'y') continue;
        if (GetLogicalDrives() & (1 << (request->letter - 'a'))) continue;
        request->type = DRIVE_FIXED;
        request->mount_point_offset = sizeof(*request);
        request->size = used + 1;
        DeviceIoControl( manager, define_drive, request, request->size, NULL, 0, &done, NULL );
    }
    CloseHandle( manager );
}

/* The command line in a file, ended by a zero, or NULL. */
static WCHAR *read_line( const WCHAR *name )
{
    DWORD size, done = 0;
    WCHAR *text = NULL;
    HANDLE file;

    file = CreateFileW( name, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL );
    if (file == INVALID_HANDLE_VALUE) return NULL;
    size = GetFileSize( file, NULL );
    if (size < 65536 && (text = HeapAlloc( GetProcessHeap(), HEAP_ZERO_MEMORY, size + sizeof(WCHAR) )) &&
        (!ReadFile( file, text, size, &done, NULL ) || done != size))
    {
        HeapFree( GetProcessHeap(), 0, text );
        text = NULL;
    }
    CloseHandle( file );
    DeleteFileW( name );
    return text;
}

/* The program may have left the console in any state, so everything is opened again. */
static void wait_for_key( DWORD code )
{
    WCHAR line[MAX_TEXT + 16];
    unsigned int used = 0, i;
    HANDLE in, out;
    INPUT_RECORD input;
    DWORD done;
    const WCHAR *p;

    out = CreateFileW( L"CONOUT$", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                       OPEN_EXISTING, 0, NULL );
    in = CreateFileW( L"CONIN$", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                      OPEN_EXISTING, 0, NULL );
    if (out == INVALID_HANDLE_VALUE || in == INVALID_HANDLE_VALUE) return;

    line[used++] = '\r';
    line[used++] = '\n';
    for (p = end_text; *p; p++)
    {
        if (p[0] != '%' || p[1] != 's')
        {
            line[used++] = *p;
            continue;
        }
        p++;
        if (code >= 0x80000000)
            for (i = 0; i < 8; i++) line[used++] = L"0123456789ABCDEF"[code >> (28 - 4 * i) & 15];
        else
        {
            WCHAR digits[12];
            unsigned int count = 0;

            do digits[count++] = '0' + code % 10; while (code /= 10);
            while (count) line[used++] = digits[--count];
        }
    }
    line[used++] = '\r';
    line[used++] = '\n';
    SetConsoleMode( out, ENABLE_PROCESSED_OUTPUT | ENABLE_WRAP_AT_EOL_OUTPUT );
    WriteConsoleW( out, line, used, &done, NULL );
    SetConsoleMode( in, 0 );
    FlushConsoleInputBuffer( in );
    while (ReadConsoleInputW( in, &input, 1, &done ) && done)
        if (input.EventType == KEY_EVENT && input.Event.KeyEvent.bKeyDown) break;
}

/* Ctrl+C is for the program. Without this it would also end the helper. */
static BOOL WINAPI on_control( DWORD event )
{
    return event == CTRL_C_EVENT || event == CTRL_BREAK_EVENT;
}

static void limit_processors( HANDLE process, unsigned int count )
{
    DWORD_PTR own, all, bit, mask = 0;

    if (!GetProcessAffinityMask( process, &own, &all )) return;
    for (bit = 1; bit && count; bit <<= 1)
        if (own & bit)
        {
            mask |= bit;
            count--;
        }
    if (mask) SetProcessAffinityMask( process, mask );
}

static HANDLE watch_children( HANDLE process, HANDLE *job )
{
    JOBOBJECT_ASSOCIATE_COMPLETION_PORT info;

    if (!(*job = CreateJobObjectW( NULL, NULL ))) return NULL;
    info.CompletionKey = *job;
    if (!(info.CompletionPort = CreateIoCompletionPort( INVALID_HANDLE_VALUE, NULL, 0, 1 ))) return NULL;
    if (!SetInformationJobObject( *job, JobObjectAssociateCompletionPortInformation, &info, sizeof(info) ))
        return NULL;
    return AssignProcessToJobObject( *job, process ) ? info.CompletionPort : NULL;
}

static void wait_for_children( HANDLE port )
{
    ULONG_PTR key;
    OVERLAPPED *data;
    DWORD message;

    while (GetQueuedCompletionStatus( port, &message, &key, &data, INFINITE ))
        if (message == JOB_OBJECT_MSG_ACTIVE_PROCESS_ZERO) break;
}

static DWORD run( const WCHAR *line )
{
    STARTUPINFOW startup;
    PROCESS_INFORMATION child;
    unsigned int cpus = 0, i;
    BOOL window = FALSE, desktop = FALSE;
    HANDLE port, job;
    const WCHAR *rest;
    WCHAR *command = NULL, *title;
    DWORD code;

    next_word( &line, option, MAX_TEXT );  /* our own name */
    while (next_word( &line, option, MAX_TEXT ) && !equal( option, L"--" ))
    {
        if (equal( option, L"/result" )) next_word( &line, result_file, MAX_PATH );
        else if (equal( option, L"/dir" )) next_word( &line, folder, MAX_PATH );
        else if (equal( option, L"/window" )) window = next_word( &line, end_text, MAX_TEXT );
        else if (equal( option, L"/desktop" )) desktop = TRUE;
        else if (equal( option, L"/drives" ))
        {
            next_word( &line, option, MAX_TEXT );
            announce_drives( option );
        }
        else if (equal( option, L"/line" ))
        {
            next_word( &line, option, MAX_TEXT );
            if (!(command = read_line( option ))) return ERROR_INVALID_PARAMETER;
        }
        else if (equal( option, L"/cpus" ))
        {
            next_word( &line, option, MAX_TEXT );
            for (i = 0; option[i] >= '0' && option[i] <= '9'; i++) cpus = cpus * 10 + option[i] - '0';
        }
        else return ERROR_INVALID_PARAMETER;
    }
    if (command) line = command;
    while (*line == ' ' || *line == '\t') line++;
    rest = line;
    if (!next_word( &rest, program, MAX_TEXT )) return ERROR_INVALID_PARAMETER;

    if (!command)
    {
        /* CreateProcess may write to the command line */
        for (i = 0; line[i]; i++) ;
        if (!(command = HeapAlloc( GetProcessHeap(), 0, (i + 1) * sizeof(WCHAR) ))) return ERROR_OUTOFMEMORY;
        do command[i] = line[i]; while (i--);
    }

    SecureZeroMemory( &startup, sizeof(startup) );
    startup.cb = sizeof(startup);
    if (window)
    {
        for (i = 0, title = program; program[i]; i++) if (program[i] == '\\') title = program + i + 1;
        startup.lpTitle = title;
        if (!open_window()) return GetLastError();
        SetConsoleTitleW( title );
    }
#ifdef AXPWIN
    if (desktop) GetDesktopWindow();
#else
    (void)desktop;
#endif
    SetConsoleCtrlHandler( on_control, TRUE );

    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = GetStdHandle( STD_INPUT_HANDLE );
    startup.hStdOutput = GetStdHandle( STD_OUTPUT_HANDLE );
    startup.hStdError = GetStdHandle( STD_ERROR_HANDLE );
    if (!CreateProcessW( program, command, NULL, NULL, TRUE, CREATE_SUSPENDED, NULL, folder[0] ? folder : NULL,
                         &startup, &child ))
    {
        code = GetLastError();
        write_result( "error", code, 10 );
        return code;
    }
    if (cpus) limit_processors( child.hProcess, cpus );
    port = watch_children( child.hProcess, &job );
    write_result( "run", 1, 10 );
    ResumeThread( child.hThread );
    CloseHandle( child.hThread );
    WaitForSingleObject( child.hProcess, INFINITE );
    if (!GetExitCodeProcess( child.hProcess, &code )) code = GetLastError();
    CloseHandle( child.hProcess );
    write_result( "exit", code, 16 );
    if (window) wait_for_key( code );
    if (window) FreeConsole();
    if (port) wait_for_children( port );
    return code;
}

void start(void)
{
    ExitProcess( run( GetCommandLineW() ));
}
