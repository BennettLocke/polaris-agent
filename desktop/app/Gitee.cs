using System;
using System.IO;
using System.Diagnostics;
using System.Threading.Tasks;

// Read a private release branch through the user's existing Git installation.
// Never checkout a repository, execute a script, or place credentials on the command line.
static class Gitee {
#if QA28
    static readonly string Source="\""+Environment.GetEnvironmentVariable("POLARIS_QA_GIT")+"\"";
    static readonly string Git=Environment.GetEnvironmentVariable("POLARIS_QA_GIT_EXE");
#else
    const string Source="https://gitee.com/b945582097/polaris-client.git";
    static readonly string Git=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
        @"Git\cmd\git.exe");
#endif
    internal static bool Installed {get{return File.Exists(Git);}}
    static void Run(string root,string args,Stream sink,long limit){
        var info=new ProcessStartInfo(Git,"-c core.hooksPath=NUL -c credential.interactive=false "+args){
            WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,
            RedirectStandardOutput=true,RedirectStandardError=true};
        info.EnvironmentVariables["GIT_TERMINAL_PROMPT"]="0";
        info.EnvironmentVariables["GCM_INTERACTIVE"]="Never";
        foreach(var key in new[]{"GIT_DIR","GIT_WORK_TREE","GIT_INDEX_FILE"})info.EnvironmentVariables.Remove(key);
        using(var p=Process.Start(info)){
            p.StandardInput.Close();
            p.ErrorDataReceived+=delegate{};p.BeginErrorReadLine();
            var drain=Task.Run(()=>{
                var buf=new byte[16384];int n;
                using(var s=p.StandardOutput.BaseStream){
                    while((n=s.Read(buf,0,buf.Length))>0){
                        if((limit-=n)<0)throw new InvalidDataException();
                        sink.Write(buf,0,n);
                    }
                }
            });
            if(!p.WaitForExit(65000)){p.Kill();throw new IOException();}
            if(!drain.Wait(5000)||p.ExitCode!=0)throw new IOException();
        }
    }
    internal static Package Download(Slots slots){
        string root=slots.FileAt("gitee.git");
        Directory.CreateDirectory(root);
        if(!File.Exists(Path.Combine(root,"HEAD")))Run(root,"init --bare .",Stream.Null,65536);
        Run(root,"fetch --quiet --no-tags --depth=1 "+Source+" refs/heads/desktop-releases",Stream.Null,65536);
        string prefix="cat-file blob FETCH_HEAD:"+Build.Channel+"/";
        string json;
        using(var data=new MemoryStream()){
            Run(root,prefix+"latest.json",data,4096);
            json=System.Text.Encoding.UTF8.GetString(data.ToArray());
        }
        var pkg=slots.Newer(json);
        string path=slots.FileAt(Guid.NewGuid().ToString("N")+".part");
        try{
            using(var sink=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                Run(root,prefix+pkg.sha+".exe",sink,pkg.size);
            slots.Stage(json,path);return pkg;
        }finally{if(File.Exists(path))File.Delete(path);}
    }
}