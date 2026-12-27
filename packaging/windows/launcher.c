// Native x64 console entry point for the Windows portable package.
// Use only the bundled host, and leave the caller's working directory intact.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

// CreateProcessW limits the entire command line to 32767 UTF-16 code units,
// including its terminator. Keep the buffers off the stack.
enum { CAPACITY = 32767 };
static WCHAR host[CAPACITY], dll[CAPACITY], command[CAPACITY];
static STARTUPINFOW startup;
static PROCESS_INFORMATION child;

static _Noreturn void fail(const char *message) {
    DWORD count = 0, written;
    while (message[count]) ++count;
    WriteFile(GetStdHandle(STD_ERROR_HANDLE), message, count, &written, NULL);
    ExitProcess(2);
}

static DWORD append(WCHAR *buffer, DWORD pos, const WCHAR *text) {
    while (*text) {
        if (pos >= CAPACITY - 1) fail("XtalRefine: path or command line too long.\r\n");
        buffer[pos++] = *text++;
    }
    buffer[pos] = L'\0';
    return pos;
}

// Only the executable name uses the special argv[0] quoting rules. Retain
// the raw suffix so the .NET host sees the original escapes and empty args.
static const WCHAR *arguments(const WCHAR *p) {
    BOOL quoted = FALSE;
    while (*p) {
        if (*p == L'"') quoted = !quoted;
        if (!quoted && (*p == L' ' || *p == L'\t')) break;
        ++p;
    }
    return p;
}

// The child shares our console and receives the same Ctrl+C/Break event.
// Wait for its own exit code even if it handles cancellation gracefully.
static BOOL WINAPI on_control(DWORD event) {
    return event == CTRL_C_EVENT || event == CTRL_BREAK_EVENT;
}

void launcher_entry(void) {
    DWORD n = GetModuleFileNameW(NULL, host, CAPACITY);
    if (!n || n >= CAPACITY) fail("XtalRefine: cannot locate launcher.\r\n");
    while (n && host[n-1] != L'\\' && host[n-1] != L'/') --n;
    if (!n) fail("XtalRefine: missing package directory.\r\n");
    host[n] = L'\0';

    append(dll, append(dll, 0, host), L"app\\XtalRefine.dll");
    if (GetFileAttributesW(dll) == INVALID_FILE_ATTRIBUTES)
        fail("XtalRefine: cannot find app\\XtalRefine.dll. Reinstall the package.\r\n");

    DWORD root = append(host, n, L".dotnet");
    if (!SetEnvironmentVariableW(L"DOTNET_ROOT", host) ||
        !SetEnvironmentVariableW(L"DOTNET_NOLOGO", L"1") ||
        !SetEnvironmentVariableW(L"DOTNET_CLI_TELEMETRY_OPTOUT", L"1"))
        fail("XtalRefine: cannot configure the bundled .NET host.\r\n");
    append(host, root, L"\\dotnet.exe");

    DWORD pos = append(command, 0, L"\"");
    pos = append(command, pos, host);
    pos = append(command, pos, L"\" \"");
    pos = append(command, pos, dll);
    pos = append(command, pos, L"\"");
    append(command, pos, arguments(GetCommandLineW()));

    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    startup.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    startup.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    SetConsoleCtrlHandler(on_control, TRUE);
    if (!CreateProcessW(host, command, NULL, NULL, TRUE, 0, NULL, NULL, &startup, &child))
        fail("XtalRefine: cannot launch .dotnet\\dotnet.exe. Check the Windows x64 package.\r\n");
    CloseHandle(child.hThread);
    DWORD code;
    if (WaitForSingleObject(child.hProcess, INFINITE) != WAIT_OBJECT_0 ||
        !GetExitCodeProcess(child.hProcess, &code))
        fail("XtalRefine: cannot retrieve the application exit code.\r\n");
    CloseHandle(child.hProcess);
    ExitProcess(code);
}
