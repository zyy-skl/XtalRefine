// Minimum Win32 surface for the native Linux test fixture. No driver is loaded.
#include <stddef.h>
#include <stdint.h>
#include <wchar.h>
typedef uint32_t DWORD;
typedef unsigned UINT;
typedef wchar_t WCHAR;
typedef void *HMODULE;
typedef struct { DWORD cb, StateFlags; WCHAR DeviceString[128]; } DISPLAY_DEVICEW;
#define MAX_PATH 260
#define WINAPI
#define LOAD_LIBRARY_SEARCH_SYSTEM32 0x800
#define DISPLAY_DEVICE_MIRRORING_DRIVER 8
#define ERROR_SUCCESS 0
#define ERROR_ENVVAR_NOT_FOUND 203
#define SEM_FAILCRITICALERRORS 1
#define SEM_NOGPFAULTERRORBOX 2
#define STD_OUTPUT_HANDLE (-11)
void SetErrorMode(int);
void SetLastError(DWORD);
DWORD GetLastError(void);
DWORD GetEnvironmentVariableW(const WCHAR *, WCHAR *, DWORD);
int EnumDisplayDevicesW(const WCHAR *, DWORD, DISPLAY_DEVICEW *, DWORD);
UINT GetSystemDirectoryW(WCHAR *, UINT);
HMODULE LoadLibraryExW(const WCHAR *, void *, DWORD);
void *GetProcAddress(HMODULE, const char *);
int GetStdHandle(int);
int WriteFile(int, const void *, DWORD, DWORD *, void *);
void ExitProcess(int);
