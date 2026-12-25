using System;
using System.Threading;

// Only for a disposable, single-operation helper process. Never call from the
// resident desktop host. The mutex owner and the synchronous action share a thread.
internal static class ForegroundInput {
    internal const string Name = @"Local\PolarisB_ForegroundInputLock";

    // Stage one supplies no operation. No mutex handle is opened in dry run.
    internal static string Dispatch(bool dryRun, Action operation) {
        if (dryRun) return Name;
        if (operation==null) throw new ArgumentNullException("operation");
        return RunInHelper(operation) ? "completed" : "blocked";
    }

    internal static bool RunInHelper(Action operation) {
        return Run(Name, 400, 2500, operation);
    }

    internal static bool Run(string name, int waitMs, int budgetMs, Action operation) {
        if (waitMs < 0 || waitMs > 2500 || budgetMs <= 0 || budgetMs > 2500)
            throw new ArgumentOutOfRangeException();
        using (var mutex = new Mutex(false, name)) {
            try {
                if (!mutex.WaitOne(waitMs)) return false;
            } catch (AbandonedMutexException) {
                // Ownership transferred, but previous input may be incomplete.
                mutex.ReleaseMutex();
                return false;
            }
            try {
                // Never release a live operation's lock from a watchdog thread.
                using (var done = new ManualResetEvent(false)) {
                    var watchdog = new Thread(delegate() {
                        if (!done.WaitOne(budgetMs)) Environment.Exit(124);
                    });
                    watchdog.IsBackground = true;
                    watchdog.Start();
                    try { operation(); }
                    finally { done.Set(); watchdog.Join(); }
                }
                return true;
            } finally { mutex.ReleaseMutex(); }
        }
    }
}
