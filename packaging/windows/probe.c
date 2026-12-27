// Windows x64 preflight. Predict the default backend without creating a CUDA
// context, loading cuBLAS or running kernels. The installed --doctor verifies it.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

enum { OZAKI = 0, NATIVE = 10, CPU = 20, UNKNOWN = 30 };
enum { LIMIT = 650, SHARED_OPTIN = 97, OZAKI_MIN_BYTES = 86016 };
typedef struct { char bytes[LIMIT + 1]; DWORD used; } Text;
static Text output, others;
static WCHAR path[MAX_PATH];
static DISPLAY_DEVICEW display;
static char adapters[4][96];

static void put(Text *s, char ch) {
    if (s->used < LIMIT) {
        s->bytes[s->used++] = ch;
        s->bytes[s->used] = 0;
    }
}
static void add(Text *s, const char *p) {
    while (*p) put(s, *p++);
}
static void number(Text *s, DWORD value) {
    if (value >= 10) number(s, value / 10);
    put(s, '0' + value % 10);
}
static char printable(unsigned ch) {
    return ch >= 32 && ch <= 126 ? (char)ch : '?';
}
static int same(const char *a, const char *b) {
    while (*a && *a == *b) { ++a; ++b; }
    return *a == *b;
}
static int has_variable(const WCHAR *name) {
    WCHAR first[1];
    SetLastError(ERROR_SUCCESS);
    return GetEnvironmentVariableW(name, first, 1) || GetLastError() != ERROR_ENVVAR_NOT_FOUND;
}

// Display adapters can include non-CUDA devices and GPUs hidden from CUDA.
// List their model names for information only. Deduplicate multi-monitor output.
static void display_models(void) {
    unsigned used = 0;
    add(&output, "Windows display adapters = ");
    for (DWORD i = 0; i < 128 && used < 4; ++i) {
        display.cb = sizeof(display);
        if (!EnumDisplayDevicesW(NULL, i, &display, 0)) break;
        if ((display.StateFlags & DISPLAY_DEVICE_MIRRORING_DRIVER) || !display.DeviceString[0]) continue;
        char *model = adapters[used];
        unsigned n = 0;
        while (n < sizeof(adapters[0]) - 1 && display.DeviceString[n]) {
            model[n] = printable(display.DeviceString[n]);
            ++n;
        }
        model[n] = 0;
        unsigned j = 0;
        while (j < used && !same(adapters[j], model)) ++j;
        if (j < used) continue;
        if (used++) add(&output, " | ");
        add(&output, model);
    }
    if (!used) add(&output, "none reported");
    add(&output, "\r\n");
}

// Match source/x64/src/Gpu.cs, including its discovery-only fallback rules.
static int supported(int sm) {
    static const int targets[] = {60,61,70,75,80,86,89,90,100,103,120};
    for (unsigned i = 0; i < sizeof(targets)/sizeof(targets[0]); ++i)
        if (sm == targets[i]) return 1;
    return 0;
}
static int failure(int code, const char *reason, DWORD status) {
    if (!output.used && !others.used) display_models();
    add(&output, code == CPU ? "Predicted auto = CPU FP64. " : "Auto mode unknown. ");
    add(&output, reason);
    if (status) { put(&output, ' '); number(&output, status); }
    return code;
}
static int discovery_error(int e) {
    switch (e) {
    case 34:  return failure(CPU, "CUDA stub driver, error", e);
    case 100: return failure(CPU, "No visible CUDA device, error", e);
    case 803: return failure(CPU, "CUDA driver mismatch, error", e);
    case 804: return failure(CPU, "CUDA compatibility unavailable, error", e);
    default:  return failure(UNKNOWN, "CUDA discovery error", e);
    }
}

static int predict(void) {
    static const WCHAR suffix[] = L"\\nvcuda.dll";
    UINT n = GetSystemDirectoryW(path, MAX_PATH);
    if (!n || n > MAX_PATH - sizeof(suffix)/sizeof(suffix[0]))
        return failure(UNKNOWN, "Cannot locate Windows system directory.", 0);
    for (unsigned i = 0; i < sizeof(suffix)/sizeof(suffix[0]); ++i) path[n+i] = suffix[i];
    HMODULE driver = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!driver) return failure(CPU, "NVIDIA driver unavailable, Windows error", GetLastError());

    // CUDA sets the visible order itself, including CUDA_VISIBLE_DEVICES.
#define CUDA_API(name, args) int (WINAPI *name) args = (void *)GetProcAddress(driver, #name)
    CUDA_API(cuInit, (unsigned));
    CUDA_API(cuDeviceGetCount, (int *));
    CUDA_API(cuDeviceGet, (int *, int));
    CUDA_API(cuDeviceComputeCapability, (int *, int *, int));
    CUDA_API(cuDeviceGetName, (char *, int, int));
    CUDA_API(cuDeviceGetAttribute, (int *, int, int));
#undef CUDA_API
    if (!cuInit || !cuDeviceGetCount) return failure(UNKNOWN, "Incomplete CUDA driver.", 0);
    int count = 0, e = cuInit(0);
    if (!e) e = cuDeviceGetCount(&count);
    if (e) return discovery_error(e);
    if (!count) return failure(CPU, "No visible CUDA devices.", 0);
    if (count < 0 || !cuDeviceGet || !cuDeviceComputeCapability || !cuDeviceGetName)
        return failure(UNKNOWN, "Cannot enumerate CUDA devices.", 0);

    int mode = -1, omitted = 0;
    for (int i = 0; i < count; ++i) {
        // Extra devices are informational. Errors there cannot change selection.
        if (mode != -1 && others.used > 200) { omitted = 1; break; }
        int d, major, minor;
        e = cuDeviceGet(&d, i);
        if (!e) e = cuDeviceComputeCapability(&major, &minor, d);
        if (e) {
            if (mode == -1) return failure(UNKNOWN, "CUDA device query error", e);
            continue;
        }
        int sm = major*10 + minor;
        int selected = mode == -1 && supported(sm);
        if (!selected && others.used > 200) {
            omitted = 1;
            continue;
        }
        char model[256];
        model[0] = model[255] = 0;
        e = cuDeviceGetName(model, sizeof(model), d);
        if (e && selected) return failure(UNKNOWN, "CUDA model query error", e);
        Text *line = selected ? &output : &others;
        if (selected) add(line, "Selected CUDA GPU ");
        else if (line->used) add(line, " | ");
        put(line, '#'); number(line, i); put(line, ' ');
        if (!e && model[0]) {
            for (unsigned j = 0; j < 95 && model[j]; ++j) put(line, printable((unsigned char)model[j]));
        } else add(line, "unknown model");
        add(line, " (sm_"); number(line, sm); put(line, ')');
        if (!selected) continue;
        int shared = 0;
        if (sm >= 80) {
            if (!cuDeviceGetAttribute) {
                add(&output, "\r\n");
                return failure(UNKNOWN, "Missing CUDA attribute API.", 0);
            }
            e = cuDeviceGetAttribute(&shared, SHARED_OPTIN, d);
            if (e) {
                add(&output, "\r\n");
                return failure(UNKNOWN, "CUDA shared memory query error", e);
            }
            add(&output, ", opt-in shared memory = "); number(&output, shared); add(&output, " B/block");
        }
        mode = sm >= 80 && shared >= OZAKI_MIN_BYTES ? OZAKI : NATIVE;
        add(&output, mode == OZAKI ? "\r\nPredicted auto = GPU Ozaki-7."
                                   : "\r\nPredicted auto = native GPU FP64. Requires CUDA 12 cuBLAS and cuBLASLt.");
    }
    if (omitted) add(&others, " | ...");
    if (mode == -1) return failure(CPU, "No visible GPU matches an embedded kernel.", 0);
    return mode;
}

void probe_entry(void) {
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX);
    int code = predict();
    if (has_variable(L"XTR_MATH")) add(&output, "\r\nXTR_MATH is set. Clear it to use the default auto mode.");
    if (has_variable(L"CUDA_VISIBLE_DEVICES")) add(&output, "\r\nCUDA_VISIBLE_DEVICES is set.");
    if (others.used) {
        add(&output, code <= NATIVE ? "\r\nOther CUDA GPUs = " : "\r\nCUDA GPUs = ");
        add(&output, others.bytes);
    }
    DWORD written;
    if (!WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), output.bytes, output.used, &written, NULL)
        || written != output.used) code = UNKNOWN;
    ExitProcess(code);
}
