/* Linked into every plugin.dll by ltdkit code build (a plugin has no C runtime start code of its own). */
int _fltused = 0x9875;                                       /* "this program uses floating point" */

/* Values with one copy per thread (__thread, _Thread_local): the table Windows reads when it loads the plugin. */
#pragma section(".tls", read, write)          /* sorts before .tls$, where clang puts the values */
#pragma section(".tls$ZZZ", read, write)
#pragma section(".CRT$XLA", read)
#pragma section(".CRT$XLZ", read)
#pragma section(".rdata$T", read)
unsigned long _tls_index = 0;
__declspec(allocate(".tls")) char _tls_start = 0;
__declspec(allocate(".tls$ZZZ")) char _tls_end = 0;
__declspec(allocate(".CRT$XLA")) void *const ltd_tls_first[2] = {0, 0};
typedef struct {
    unsigned long long start, end, index, callbacks;
    unsigned long zero_fill, characteristics;
} LtdTlsTable;
__declspec(allocate(".rdata$T")) const LtdTlsTable _tls_used = {
    (unsigned long long)&_tls_start, (unsigned long long)&_tls_end, (unsigned long long)&_tls_index, (unsigned long long)&ltd_tls_first[0], 0, 0};

/* Windows reads that table only when the plugin uses something of Windows, so every plugin does. */
__declspec(dllimport) unsigned long __stdcall GetCurrentThreadId(void);
unsigned long ltd_uses_windows(void) { return GetCurrentThreadId(); }
