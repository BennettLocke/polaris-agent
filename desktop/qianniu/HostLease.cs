using System;
using System.Threading;

internal static class HostLease {
    const string Name=@"Local\PolarisB_ReceptionLease";
    internal static bool Try(Action action) {
        return Try(Name,action);
    }
    internal static bool Try(string name,Action action) {
        using(var lease=new Mutex(false,name)) {
            try { if(!lease.WaitOne(0))return false; }
            catch(AbandonedMutexException) { lease.ReleaseMutex(); return false; }
            try { action();return true; }
            finally { lease.ReleaseMutex(); }
        }
    }
    internal static bool Armed() {
        string token=Environment.GetEnvironmentVariable("POLARIS_RECEPTION_LEASE");
        if(String.IsNullOrEmpty(token))return false;
        try { using(var signal=EventWaitHandle.OpenExisting(token))return signal.WaitOne(0); }
        catch(WaitHandleCannotBeOpenedException) { return false; }
        catch(UnauthorizedAccessException) { return false; }
        catch(ArgumentException) { return false; }
    }
}
