/* ULTRON.exe: starts the bundled Python inside this process. No installation, no administrator rights, no console.
 *
 * Libraries are loaded only from this folder and from Windows itself, never from the current folder or PATH.
 */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0A00 /* Windows 10 */
#endif
#include <windows.h>
#include <shellapi.h>

typedef int (*PyMain)(int, wchar_t **);

static int fail(const wchar_t *text) {
    MessageBoxW(NULL, text, L"ULTRON", MB_OK | MB_ICONERROR | MB_SETFOREGROUND);
    return 1;
}

static int join(wchar_t *out, const wchar_t *folder, const wchar_t *name) {
    if (lstrlenW(folder) + lstrlenW(name) >= 32000) return 0;
    lstrcpyW(out, folder);
    lstrcatW(out, name);
    return 1;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command, int show) {
    static wchar_t root[32768], path[32768];
    (void)instance; (void)previous; (void)command; (void)show;
    HeapSetInformation(NULL, HeapEnableTerminationOnCorruption, NULL, 0);
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX); /* a removed drive must not show Windows' own box */

    DWORD length = GetModuleFileNameW(NULL, root, 32000);
    if (length == 0 || length >= 32000) return fail(L"I could not find my own folder, Sir. Please move ULTRON to a shorter path.");
    while (length > 0 && root[length - 1] != L'\\') length--;
    root[length] = 0;

    if (!SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS)) return fail(L"ULTRON needs Windows 10 or Windows 11, Sir.");
    if (!join(path, root, L"app\\python")) return fail(L"The path to my folder is too long, Sir.");
    AddDllDirectory(path);
    join(path, root, L"app\\python\\msvcp140.dll");
    LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    join(path, root, L"app\\python\\python314.dll");
    HMODULE python = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!python)
        return fail(L"Some of my files are missing or blocked, Sir.\n\nPlease copy the whole ULTRON folder again. If your antivirus removed a file, "
                    L"the troubleshooting guide explains what to do.");
    PyMain py_main = (PyMain)(void *)GetProcAddress(python, "Py_Main");
    if (!py_main) return fail(L"My Python files do not match this program, Sir. Please copy the whole ULTRON folder again.");

    int given = 0;
    wchar_t **words = CommandLineToArgvW(GetCommandLineW(), &given);
    static wchar_t *args[64];
    int count = 0;
    args[count++] = words ? words[0] : root;
    args[count++] = L"-I"; /* ignore the user's Python settings and folders */
    args[count++] = L"-B"; /* never write cache files next to the program */
    args[count++] = L"-X";
    args[count++] = L"utf8";
    args[count++] = L"-c";
    args[count++] = L"from ultron.launcher.main import console_main; console_main()";
    for (int i = 1; i < given && count < 63; i++) args[count++] = words[i];
    int code = py_main(count, args);
    if (code != 0) return fail(L"I could not start, Sir. Please open the troubleshooting guide in the docs folder.");
    return 0;
}
