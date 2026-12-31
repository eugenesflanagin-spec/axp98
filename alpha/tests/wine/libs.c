/*
 * Libraries that Wine builds for i386 only and that existed for Alpha too, or that need a C++ library: each is used once.
 * With the name of a video file as argument the pictures of the video are decoded too.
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
// libraries: ole32 oleaut32
#define COBJMACROS
#define INITGUID
#include <stdio.h>
#include <windows.h>
#include <ole2.h>
#include <olectl.h>
#include <vfw.h>
#include <dplay.h>
#include <dplobby.h>
#include <dmusici.h>
#include <dmusics.h>
#include <msxml2.h>

static int tests, bad;
static void check( int good, const char *name, HRESULT hr )
{
    tests++;
    if (!good) bad++;
    printf( "%s %s (%08lx)\n", good ? "ok  " : "FAIL", name, hr );
}
static void *get( const char *dll, const char *name )
{
    void *p = (void *)GetProcAddress( LoadLibraryA( dll ), name );
    if (!p) { printf( "%s.%s, error %lu\n", dll, name, GetLastError() ); check( 0, dll, E_FAIL ); }
    return p;
}
static BOOL CALLBACK provider( GUID *guid, char *name, DWORD major, DWORD minor, void *arg ) { ++*(int *)arg; return TRUE; }

static void test_olepro32(void)
{
    HRESULT (WINAPI *create)( FONTDESC *, REFIID, void ** ) = get( "olepro32.dll", "OleCreateFontIndirect" );
    FONTDESC desc = { sizeof(desc), (WCHAR *)L"Tahoma", { { 123400 } }, FW_BOLD, DEFAULT_CHARSET, TRUE, FALSE, FALSE };
    IFont *font;
    CY size = { { 0 } };
    BOOL italic = FALSE;
    HRESULT hr;

    if (!create) return;
    hr = create( &desc, &IID_IFont, (void **)&font );
    if (!hr) { IFont_get_Size( font, &size ); IFont_get_Italic( font, &italic ); IFont_Release( font ); }
    check( !hr && size.Lo >= 118000 && size.Lo <= 128000 && italic, "olepro32: font object", hr );
}

static void test_dplayx(void)
{
    HRESULT (WINAPI *enumerate)( LPDPENUMDPCALLBACKA, void * ) = get( "dplayx.dll", "DirectPlayEnumerateA" );
    HRESULT (WINAPI *lobby)( GUID *, LPDIRECTPLAYLOBBYA *, IUnknown *, void *, DWORD ) = get( "dplayx.dll", "DirectPlayLobbyCreateA" );
    IDirectPlayLobby *dpl;
    IDirectPlay4 *dp;
    int count = 0;
    HRESULT hr;

    if (!enumerate || !lobby) return;
    hr = enumerate( provider, &count );
    check( !hr && count > 0, "dplayx: list of providers", hr ); printf( "     %d providers\n", count );
    hr = lobby( NULL, &dpl, NULL, NULL, 0 );
    check( !hr, "dplayx: lobby object", hr );
    if (!hr) IDirectPlayLobby_Release( dpl );
    hr = CoCreateInstance( &CLSID_DirectPlay, NULL, CLSCTX_INPROC_SERVER, &IID_IDirectPlay4A, (void **)&dp );
    check( !hr, "dplayx: DirectPlay object through the registry", hr );
    if (!hr) IDirectPlayX_Release( dp );
}

static void test_dmusic(void)
{
    static const struct { const CLSID *clsid; const IID *iid; const char *name; } objects[] =
    {
        { &CLSID_DirectMusicSynth, &IID_IDirectMusicSynth, "dmsynth: synthesizer" },
        { &CLSID_DirectMusicPerformance, &IID_IDirectMusicPerformance, "dmime: performance" },
        { &CLSID_DirectMusicBand, &IID_IDirectMusicBand, "dmband: band" },
        { &CLSID_DirectMusicStyle, &IID_IDirectMusicStyle, "dmstyle: style" },
        { &CLSID_DirectMusicComposer, &IID_IDirectMusicComposer, "dmcompos: composer" },
    };
    int i;

    for (i = 0; i < sizeof(objects) / sizeof(objects[0]); i++)
    {
        IUnknown *unk;
        HRESULT hr = CoCreateInstance( objects[i].clsid, NULL, CLSCTX_INPROC_SERVER, objects[i].iid, (void **)&unk );
        check( !hr, objects[i].name, hr );
        if (!hr) IUnknown_Release( unk );
    }
}

static void test_msxml3(void)
{
    BSTR xml = SysAllocString( L"<a><b n='7'>text \x00e4</b><b/></a>" ), query = SysAllocString( L"/a/b[@n > 5]" ), text = NULL;
    IXMLDOMDocument *doc;
    IXMLDOMNode *node = NULL;
    VARIANT_BOOL loaded = 0;
    HRESULT hr = CoCreateInstance( &CLSID_DOMDocument30, NULL, CLSCTX_INPROC_SERVER, &IID_IXMLDOMDocument, (void **)&doc );

    if (!hr) hr = IXMLDOMDocument_loadXML( doc, xml, &loaded );
    if (!hr) hr = IXMLDOMDocument_selectSingleNode( doc, query, &node );
    if (!hr) hr = IXMLDOMNode_get_text( node, &text );
    check( !hr && loaded == VARIANT_TRUE && !wcscmp( text, L"text \x00e4" ), "msxml3: text found with a query", hr );
}

/* every picture of the test video has one colour: red, green, blue */
static void test_video( const char *file )
{
    static const char *names[] = { "red", "green", "blue" };
    /* there is no import library of avifil32 in a normal build */
    void (WINAPI *init)(void) = get( "avifil32.dll", "AVIFileInit" );
    HRESULT (WINAPI *open)( IAVIStream **, const char *, DWORD, LONG, UINT, CLSID * ) = get( "avifil32.dll", "AVIStreamOpenFromFileA" );
    HRESULT (WINAPI *get_info)( IAVIStream *, AVISTREAMINFOA *, LONG ) = get( "avifil32.dll", "AVIStreamInfoA" );
    IGetFrame * (WINAPI *get_open)( IAVIStream *, BITMAPINFOHEADER * ) = get( "avifil32.dll", "AVIStreamGetFrameOpen" );
    void * (WINAPI *get_frame)( IGetFrame *, LONG ) = get( "avifil32.dll", "AVIStreamGetFrame" );
    HRESULT (WINAPI *get_close)( IGetFrame * ) = get( "avifil32.dll", "AVIStreamGetFrameClose" );
    IAVIStream *stream;
    IGetFrame *frames;
    AVISTREAMINFOA info;
    HRESULT hr;
    int i;

    if (!init || !open || !get_info || !get_open || !get_frame || !get_close) return;
    init();
    hr = open( &stream, file, streamtypeVIDEO, 0, OF_READ, NULL );
    if (hr) { check( 0, "video file", hr ); return; }
    get_info( stream, &info, sizeof(info) );
    printf( "     %.4s, %ld pictures\n", (char *)&info.fccHandler, info.dwLength );
    frames = get_open( stream, NULL );
    check( frames != NULL, "iccvid: decoder found", E_FAIL );
    for (i = 0; frames && i < 3; i++)
    {
        BITMAPINFOHEADER *bmi = get_frame( frames, i * info.dwLength / 3 + 1 );
        int stride, x, y, wrong = 0;

        if (!bmi || bmi->biBitCount != 24) { check( 0, names[i], bmi ? bmi->biBitCount : 0 ); continue; }
        stride = (bmi->biWidth * 3 + 3) & ~3;
        for (y = 0; y < abs(bmi->biHeight); y++) for (x = 0; x < bmi->biWidth; x++)
        {
            BYTE *p = (BYTE *)(bmi + 1) + y * stride + x * 3;  /* blue, green, red */
            if (p[2 - i] < 200 || p[(3 - i) % 3] > 60 || p[(4 - i) % 3] > 60) wrong++;
        }
        printf( "     %s, %ldx%ld, %d wrong points\n", names[i], bmi->biWidth, bmi->biHeight, wrong );
        check( !wrong, names[i], S_OK );
    }
    if (frames) get_close( frames );
    IAVIStream_Release( stream );
}

int main( int argc, char **argv )
{
    CoInitialize( NULL );
    test_olepro32();
    test_dplayx();
    test_dmusic();
    test_msxml3();
    if (argc > 1) test_video( argv[1] );
    printf( "%d of %d passed\n", tests - bad, tests );
    fflush( stdout );
    return bad;
}
