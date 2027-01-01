/* setup.c - a setup program, its uninstaller and the program that they install, for the tests of the menu entries
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 *
 * It is one program file with several names, and does what its name says:
 *
 *   setup.exe             installs C:\Quest and makes shortcuts with IShellLink, as most setup programs do
 *   setup.exe late        ends at once; a second program makes the shortcuts 5 seconds later
 *   setup.exe group       makes them by asking the Program Manager (DDE), as programs of the time of Windows 3.1 do
 *   setup.exe bare        makes no shortcut at all, only C:\Bare
 *   setup.exe twins       makes no shortcut and two programs, so that it is not clear which one is meant
 *   setup.exe disc        installs nothing on C:, and makes a shortcut to TOOLS\TOOL.EXE on its own drive
 *   tool.exe              as below, and the title tells whether it finds \DATA\LEVEL.DAT on its drive
 *   unquest.exe           removes everything again. It copies itself into the temporary folder first, as real ones do
 *   any other name        a window that has its arguments in the title and ends when it is closed, or after 60 seconds
 */
#define COBJMACROS
#include <windows.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <ddeml.h>
#include <stdio.h>
#include <string.h>

#define KEY "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Quest"

static const GUID class_link = { 0x00021401, 0, 0, { 0xC0, 0, 0, 0, 0, 0, 0, 0x46 } };
static const GUID iid_link = { 0x000214EE, 0, 0, { 0xC0, 0, 0, 0, 0, 0, 0, 0x46 } };
static const GUID iid_file = { 0x0000010b, 0, 0, { 0xC0, 0, 0, 0, 0, 0, 0, 0x46 } };
static char self[MAX_PATH], group[MAX_PATH];

static void make_link( const char *name, const char *target, const char *arguments, const char *folder )
{
    char path[MAX_PATH];
    WCHAR wide[MAX_PATH];
    IShellLinkA *link;
    IPersistFile *file;

    sprintf( path, "%s\\%s.lnk", group, name );
    if (CoCreateInstance( &class_link, NULL, CLSCTX_INPROC_SERVER, &iid_link, (void **)&link )) return;
    IShellLinkA_SetPath( link, target );
    IShellLinkA_SetArguments( link, arguments );
    IShellLinkA_SetWorkingDirectory( link, folder );
    /* a description with a line break, which must not add a line to the entry */
    IShellLinkA_SetDescription( link, "A line\nX-Second=line" );
    IShellLinkA_QueryInterface( link, &iid_file, (void **)&file );
    MultiByteToWideChar( CP_ACP, 0, path, -1, wide, MAX_PATH );
    IPersistFile_Save( file, wide, TRUE );
    IPersistFile_Release( file );
    IShellLinkA_Release( link );
}

static HDDEDATA CALLBACK no_answer( UINT type, UINT format, HCONV conv, HSZ a, HSZ b, HDDEDATA data, ULONG_PTR x,
                                    ULONG_PTR y )
{
    return NULL;
}

static void ask_program_manager(void)
{
    static const char *const commands[] = {
        "[CreateGroup(Quest Group)]", "[AddItem(C:\\Quest\\QUEST.EXE one two,Quest)]",
        "[AddItem(C:\\Quest\\UNQUEST.EXE,Uninstall Quest)]" };
    DWORD id = 0, result;
    HCONV conv;
    HSZ name;
    int i;

    DdeInitializeA( &id, no_answer, APPCLASS_STANDARD | APPCMD_CLIENTONLY, 0 );
    name = DdeCreateStringHandleA( id, "PROGMAN", CP_WINANSI );
    if (!(conv = DdeConnect( id, name, name, NULL ))) return;
    for (i = 0; i < 3; i++)
        DdeClientTransaction( (BYTE *)commands[i], strlen( commands[i] ) + 1, conv, 0, 0, XTYP_EXECUTE, 30000, &result );
    DdeDisconnect( conv );
    DdeUninitialize( id );
}

static void start( const char *program, const char *arguments )
{
    char line[2 * MAX_PATH];
    STARTUPINFOA info;
    PROCESS_INFORMATION child;

    memset( &info, 0, sizeof(info) );
    info.cb = sizeof(info);
    sprintf( line, "\"%s\" %s", program, arguments );
    CreateProcessA( NULL, line, NULL, NULL, FALSE, 0, NULL, "C:\\", &info, &child );
}

static void set_value( const char *name, const char *value )
{
    HKEY key;

    if (RegCreateKeyA( HKEY_LOCAL_MACHINE, KEY, &key )) return;
    RegSetValueExA( key, name, 0, REG_SZ, (BYTE *)value, strlen( value ) + 1 );
    RegCloseKey( key );
}

static void install( const char *how )
{
    FILE *text;

    if (!strcmp( how, "bare" ) || !strcmp( how, "twins" ))
    {
        BOOL twins = *how == 't';

        CreateDirectoryA( "C:\\Bare", NULL );
        CopyFileA( self, twins ? "C:\\Bare\\ONE.EXE" : "C:\\Bare\\BARE.EXE", FALSE );
        if (twins) CopyFileA( self, "C:\\Bare\\TWO.EXE", FALSE );
        CopyFileA( self, "C:\\Bare\\SETUP.EXE", FALSE );
        return;
    }
    if (!strcmp( how, "disc" ))
    {
        char target[] = "X:\\TOOLS\\TOOL.EXE", folder[] = "X:\\TOOLS";

        target[0] = folder[0] = self[0];
        CreateDirectoryA( group, NULL );
        make_link( "Disc Tool", target, "", folder );
        return;
    }
    if (!strcmp( how, "late" ))
    {
        CreateDirectoryA( "C:\\Quest", NULL );
        CopyFileA( self, "C:\\Quest\\SETUP.EXE", FALSE );
        start( "C:\\Quest\\SETUP.EXE", "second" );
        return;
    }
    if (!strcmp( how, "second" )) Sleep( 5000 );
    CreateDirectoryA( "C:\\Quest", NULL );
    CopyFileA( self, "C:\\Quest\\QUEST.EXE", FALSE );
    CopyFileA( self, "C:\\Quest\\UNQUEST.EXE", FALSE );
    if ((text = fopen( "C:\\Quest\\README.TXT", "w" )))
    {
        fputs( "Quest\n", text );
        fclose( text );
    }
    set_value( "DisplayName", "Quest" );
    set_value( "UninstallString", "C:\\Quest\\UNQUEST.EXE" );
    if (!strcmp( how, "group" ))
    {
        ask_program_manager();
        return;
    }
    CreateDirectoryA( group, NULL );
    make_link( "Quest", "C:\\Quest\\QUEST.EXE", "/a \"b c\" \\\"d", "C:\\Quest" );
    make_link( "Read Me", "C:\\Quest\\README.TXT", "", "C:\\Quest" );
    make_link( "Uninstall Quest", "C:\\Quest\\UNQUEST.EXE", "", "C:\\Quest" );
}

static void uninstall( const char *how )
{
    static const char *const names[] = { "Quest", "Read Me", "Uninstall Quest" };
    static const char *const files[] = { "QUEST.EXE", "UNQUEST.EXE", "README.TXT", "SETUP.EXE" };
    char path[MAX_PATH];
    int i;

    if (strcmp( how, "now" ))
    {
        GetTempPathA( MAX_PATH, path );
        strcat( path, "unquest.exe" );
        CopyFileA( self, path, FALSE );
        start( path, "now" );
        return;
    }
    Sleep( 2000 );
    for (i = 0; i < 3; i++)
    {
        sprintf( path, "%s\\%s.lnk", group, names[i] );
        DeleteFileA( path );
    }
    RemoveDirectoryA( group );
    for (i = 0; i < 4; i++)
    {
        sprintf( path, "C:\\Quest\\%s", files[i] );
        DeleteFileA( path );
    }
    RemoveDirectoryA( "C:\\Quest" );
    RegDeleteKeyA( HKEY_LOCAL_MACHINE, KEY );
}

static void show_window( HINSTANCE instance, const char *arguments, int show )
{
    static const char name[] = "QuestClass";
    char title[400], folder[MAX_PATH];
    WNDCLASSA class;
    HWND window;
    MSG msg;

    memset( &class, 0, sizeof(class) );
    class.lpfnWndProc = DefWindowProcA;
    class.hInstance = instance;
    class.lpszClassName = name;
    class.hIcon = LoadIconA( instance, MAKEINTRESOURCEA(1) );
    class.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
    RegisterClassA( &class );
    GetCurrentDirectoryA( MAX_PATH, folder );
    sprintf( title, "Quest [%.200s] in %.150s", arguments, folder );
    if (!lstrcmpiA( strrchr( self, '\\' ) + 1, "tool.exe" ))
    {
        char level[] = "X:\\DATA\\LEVEL.DAT";

        level[0] = self[0];
        strcat( title, GetFileAttributesA( level ) == (DWORD)-1 ? ", no level" : ", with its level" );
    }
    window = CreateWindowA( name, title, WS_OVERLAPPEDWINDOW, 60, 60, 420, 200, 0, 0, instance, NULL );
    ShowWindow( window, show );
    SetTimer( window, 1, 60000, NULL );
    while (IsWindow( window ) && GetMessageA( &msg, 0, 0, 0 ))
    {
        if (msg.message == WM_TIMER) break;
        DispatchMessageA( &msg );
    }
}

int WINAPI WinMain( HINSTANCE instance, HINSTANCE previous, LPSTR arguments, int show )
{
    const char *name;

    GetModuleFileNameA( NULL, self, MAX_PATH );
    name = strrchr( self, '\\' ) + 1;
    CoInitialize( NULL );
    SHGetSpecialFolderPathA( 0, group, CSIDL_PROGRAMS, TRUE );
    strcat( group, "\\Quest Group" );
    if (!lstrcmpiA( name, "setup.exe" )) install( arguments );
    else if (!lstrcmpiA( name, "unquest.exe" )) uninstall( arguments );
    else show_window( instance, arguments, show );
    return 0;
}
