/* fixedtime.c - a library for LD_PRELOAD: the date and time stand still (nearly), all other clocks go on
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 * Two programs that are started one after the other then deal the same cards and show the same time.
 * FIXED_TIME: seconds since 1970. FIXED_START: the monotonic clock at the start, in seconds. The time runs 10,000 times
 * slower than it should: a clock that does not move at all stops Wine. */
#define _GNU_SOURCE
#include <stdlib.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

static int fixed( struct timespec *ts )
{
    static long long base, start;
    struct timespec now;
    long long gone;

    if (!base)
    {
        const char *t = getenv( "FIXED_TIME" ), *s = getenv( "FIXED_START" );
        start = s ? atoll( s ) : 0;
        base = t ? atoll( t ) : 1;
    }
    syscall( SYS_clock_gettime, CLOCK_MONOTONIC, &now );
    gone = ((now.tv_sec - start) * 1000000000LL + now.tv_nsec) / 10000;
    ts->tv_sec = base + gone / 1000000000;
    ts->tv_nsec = gone % 1000000000;
    return 0;
}

int clock_gettime( clockid_t id, struct timespec *ts )
{
    if (id == CLOCK_REALTIME || id == CLOCK_REALTIME_COARSE) return fixed( ts );
    return syscall( SYS_clock_gettime, id, ts );
}

int gettimeofday( struct timeval *tv, void *zone )
{
    struct timespec ts;
    fixed( &ts );
    if (tv) { tv->tv_sec = ts.tv_sec; tv->tv_usec = ts.tv_nsec / 1000; }
    return 0;
}

time_t time( time_t *t )
{
    struct timespec ts;
    fixed( &ts );
    if (t) *t = ts.tv_sec;
    return ts.tv_sec;
}
