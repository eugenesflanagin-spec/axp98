/*
 * A service that writes down its own file and the processor that it was compiled for. build.sh makes it for i386 too.
 * Usage: svcwho make NAME makes the service NAME, with this program in the system folder. This is how the setup program
 * of a service does it. svcwho start NAME starts it and waits until it runs, svcwho remove NAME stops and removes it.
 *
 * Copyright 2026 Eugene Flanagin
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 *
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public
 * License along with this library; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA 02110-1301, USA
 */
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "windef.h"
#include "winbase.h"
#include "winsvc.h"

#ifdef __alpha__
#define PROCESSOR "alpha"
#elif defined(__i386__)
#define PROCESSOR "i386"
#else
#define PROCESSOR "other"
#endif

static SERVICE_STATUS status = { SERVICE_WIN32_OWN_PROCESS, SERVICE_RUNNING, SERVICE_ACCEPT_STOP };
static SERVICE_STATUS_HANDLE handle;
static HANDLE stop;

static void WINAPI control( DWORD code )
{
    if (code == SERVICE_CONTROL_STOP) status.dwCurrentState = SERVICE_STOPPED;
    SetServiceStatus( handle, &status );
    if (code == SERVICE_CONTROL_STOP) SetEvent( stop );
}

static void WINAPI service_main( DWORD argc, char **argv )
{
    char path[MAX_PATH];
    FILE *file;

    stop = CreateEventA( NULL, TRUE, FALSE, NULL );
    handle = RegisterServiceCtrlHandlerA( argv[0], control );
    GetModuleFileNameA( NULL, path, sizeof(path) );
    if ((file = fopen( "C:\\svcwho.txt", "w" )))
    {
        fprintf( file, "%s %s\n", PROCESSOR, path );
        fclose( file );
    }
    SetServiceStatus( handle, &status );
    WaitForSingleObject( stop, INFINITE );
}

int main( int argc, char *argv[] )
{
    static SERVICE_TABLE_ENTRYA table[] = { { (char *)"svcwho", service_main }, { NULL, NULL } };
    SC_HANDLE manager, service;
    SERVICE_STATUS now;
    BOOL ret = FALSE;
    int i;

    if (argc < 3) return !StartServiceCtrlDispatcherA( table );
    manager = OpenSCManagerA( NULL, NULL, SC_MANAGER_ALL_ACCESS );
    if (!strcmp( argv[1], "make" ))
        service = CreateServiceA( manager, argv[2], argv[2], SERVICE_ALL_ACCESS, SERVICE_WIN32_OWN_PROCESS, SERVICE_DEMAND_START,
                                  SERVICE_ERROR_NORMAL, "%SystemRoot%\\system32\\svcwho.exe", NULL, NULL, NULL, NULL, NULL );
    else
        service = OpenServiceA( manager, argv[2], SERVICE_ALL_ACCESS );
    if (service) ret = TRUE;
    if (ret && !strcmp( argv[1], "start" ))
    {
        ret = StartServiceA( service, 0, NULL );
        for (i = 0; ret && i < 300; i++)
        {
            if (!QueryServiceStatus( service, &now ) || now.dwCurrentState != SERVICE_START_PENDING) break;
            Sleep( 100 );
        }
        if (ret && now.dwCurrentState != SERVICE_RUNNING) { ret = FALSE; SetLastError( now.dwWin32ExitCode ); }
    }
    if (ret && !strcmp( argv[1], "remove" ))
    {
        ControlService( service, SERVICE_CONTROL_STOP, &now );
        ret = DeleteService( service );
    }
    if (!ret) printf( "%s %s: error %lu\n", argv[1], argv[2], GetLastError() );
    return !ret;
}
