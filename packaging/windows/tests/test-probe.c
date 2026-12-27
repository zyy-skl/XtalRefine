// From the probe directory: cc -std=c11 -Wall -Wextra -Werror -Itests tests/test-probe.c -o test-probe && ./test-probe
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include "../probe.c"

static struct {
    int unavailable, init_error, count_error, count, sm[64], shared, name_error, attr_error;
    int failed_device, xtr_math, visible, attr_queries, exit_code, long_names;
    const char *missing_symbol;
    DWORD last_error;
} sim;
static int cases;
static void reset(void) {
    memset(&sim, 0, sizeof(sim));
    sim.failed_device = sim.exit_code = -1;
    sim.count = 1;
    sim.sm[0] = 86;
    sim.shared = 101376;
    memset(&output, 0, sizeof(output));
    memset(&others, 0, sizeof(others));
}
static void check(int code, const char *match) {
    probe_entry();
    if (sim.exit_code != code || !strstr(output.bytes, match)) {
        fprintf(stderr, "Expected %d, %s. Observed %d, %s\n", code, match, sim.exit_code, output.bytes);
        assert(0);
    }
    assert(strlen(output.bytes) == output.used && output.used <= 650);
    ++cases;
}
void SetErrorMode(int mode) { assert(mode == 3); }
void SetLastError(DWORD e) { sim.last_error = e; }
DWORD GetLastError(void) { return sim.last_error; }
DWORD GetEnvironmentVariableW(const WCHAR *name, WCHAR *value, DWORD len) {
    assert(value && len == 1);
    if (!wcscmp(name, L"XTR_MATH") ? sim.xtr_math : sim.visible) return 2;
    sim.last_error = ERROR_ENVVAR_NOT_FOUND;
    return 0;
}
int EnumDisplayDevicesW(const WCHAR *name, DWORD i, DISPLAY_DEVICEW *out, DWORD flags) {
    assert(!name && !flags && out->cb == sizeof(*out));
    if (i > 3) return 0;
    out->StateFlags = i == 3 ? DISPLAY_DEVICE_MIRRORING_DRIVER : 0;
    wcscpy(out->DeviceString, i == 2 ? L"AMD Radeon" : i == 3 ? L"Mirror" : L"Intel Arc");
    return 1;
}
UINT GetSystemDirectoryW(WCHAR *s, UINT len) {
    assert(len >= 20);
    wcscpy(s, L"C:\\Windows\\System32");
    return wcslen(s);
}
HMODULE LoadLibraryExW(const WCHAR *s, void *reserved, DWORD flags) {
    assert(!wcscmp(s, L"C:\\Windows\\System32\\nvcuda.dll"));
    assert(!reserved && flags == LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (sim.unavailable) { sim.last_error = 126; return NULL; }
    return &sim;
}
static int cuInit(unsigned f) { assert(!f); return sim.init_error; }
static int cuDeviceGetCount(int *out) { *out = sim.count; return sim.count_error; }
static int cuDeviceGet(int *d, int i) { *d = i; return i == sim.failed_device ? 999 : 0; }
static int cuDeviceComputeCapability(int *major, int *minor, int d) {
    *major = sim.sm[d] / 10;
    *minor = sim.sm[d] % 10;
    return 0;
}
static int cuDeviceGetName(char *out, int length, int d) {
    if (sim.long_names) memset(out, '\x80', length);
    else snprintf(out, length, "Test GPU %d", d);
    return sim.name_error;
}
static int cuDeviceGetAttribute(int *out, int a, int d) {
    assert(a == 97 && sim.sm[d] >= 80);
    ++sim.attr_queries;
    *out = sim.shared;
    return sim.attr_error;
}
void *GetProcAddress(HMODULE m, const char *s) {
    assert(m == &sim);
    if (sim.missing_symbol && !strcmp(s, sim.missing_symbol)) return NULL;
#define MAP(x) if (!strcmp(s, #x)) return (void *)x
    MAP(cuInit); MAP(cuDeviceGetCount); MAP(cuDeviceGet);
    MAP(cuDeviceComputeCapability); MAP(cuDeviceGetName); MAP(cuDeviceGetAttribute);
#undef MAP
    assert(0);
}
int GetStdHandle(int n) { assert(n == -11); return n; }
int WriteFile(int h, const void *buf, DWORD n, DWORD *written, void *unused) {
    assert(h == -11 && !unused && n <= 650);
    const unsigned char *p = buf;
    for (DWORD i = 0; i < n; ++i) assert((p[i]>=32 && p[i]<=126) || p[i]=='\r' || p[i]=='\n');
    *written = n;
    return 1;
}
void ExitProcess(int code) { sim.exit_code = code; }
int main(void) {
    int targets[] = {60,61,70,75,80,86,89,90,100,103,120};
    for (unsigned i = 0; i < sizeof(targets)/sizeof(targets[0]); ++i) {
        reset(); sim.sm[0] = targets[i];
        if (targets[i] < 80) check(10, "Requires CUDA 12 cuBLAS and cuBLASLt");
        else check(0, "GPU Ozaki-7");
        assert(sim.attr_queries == (targets[i] >= 80));
    }
    reset(); sim.shared = 86015; check(10, "native GPU FP64");
    reset(); sim.shared = 86016; check(0, "86016 B/block");
    reset(); sim.unavailable = 1; check(20, "Windows display adapters = Intel Arc | AMD Radeon\r\n");
    assert(strstr(output.bytes, "NVIDIA driver unavailable, Windows error 126"));
    reset(); sim.count = 0; sim.visible = 1; check(20, "CUDA_VISIBLE_DEVICES is set.");
    reset(); sim.xtr_math = 1; check(0, "XTR_MATH is set.");
    reset(); sim.count = 3; sim.sm[0] = 87; sim.sm[1] = 75; sim.sm[2] = 90;
    check(10, "Selected CUDA GPU #1 Test GPU 1 (sm_75)");
    assert(strstr(output.bytes, "Test GPU 0 (sm_87)") && strstr(output.bytes, "Test GPU 2 (sm_90)"));
    reset(); sim.count = 2; sim.sm[0] = 87; sim.sm[1] = 121; check(20, "No visible GPU matches");
    int errors[] = {34,100,803,804,999,1};
    for (unsigned i = 0; i < sizeof(errors)/sizeof(errors[0]); ++i) {
        reset(); sim.init_error = errors[i]; check(i < 4 ? 20 : 30, "error");
        reset(); sim.count_error = errors[i]; check(i < 4 ? 20 : 30, "error");
    }
    reset(); sim.name_error = 222; check(30, "CUDA model query error 222");
    reset(); sim.attr_error = 100; check(30, "CUDA shared memory query error 100");
    reset(); sim.failed_device = 0; check(30, "CUDA device query error 999");
    reset(); sim.count = 2; sim.failed_device = 1; check(0, "GPU Ozaki-7");
    reset(); sim.missing_symbol = "cuDeviceGetAttribute"; check(30, "Missing CUDA attribute");
    reset(); sim.missing_symbol = "cuInit"; check(30, "Incomplete CUDA driver");
    reset(); sim.count = 64; sim.xtr_math = sim.visible = sim.long_names = 1;
    for (int i = 0; i < 63; ++i) sim.sm[i] = 52;
    sim.sm[63] = 120; check(0, "Selected CUDA GPU #63");
    assert(strstr(output.bytes, "GPU Ozaki-7"));
    printf("%d synthetic Win32/CUDA cases passed.\n", cases);
}
