// Build-time verification only. Sends generated pixels to exactly the reader embedded in the EXE.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Web.Script.Serialization;
using System.Collections.Generic;
class TestPipe01 {
    static int Main(){
        string root=Path.GetFullPath(@"build\AutoIM\Reader15");
        var type=Assembly.LoadFrom(Path.GetFullPath(@"build\OneShot01.exe")).GetType("OneShot01");
        var method=type.GetMethod("LaunchReader",BindingFlags.Static|BindingFlags.NonPublic);
        using(var p=(Process)method.Invoke(null,new object[]{root})){
            var js=new JavaScriptSerializer();
            foreach(string expected in new[]{"empty","ready","title","draft"}){
                byte[] frame=File.ReadAllBytes(Path.GetFullPath(@"build\send01-"+expected+".frame"));
                p.StandardInput.BaseStream.Write(frame,0,frame.Length);
                p.StandardInput.BaseStream.Flush();
                string line=p.StandardOutput.ReadLine();
                Console.WriteLine(line);
                if(line==null||js.Deserialize<Dictionary<string,object>>(line)["state"].ToString()!=expected)return 1;
            }
            p.StandardInput.Close();
            return p.WaitForExit(5000)?p.ExitCode:2;
        }
    }
}
