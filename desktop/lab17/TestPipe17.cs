// No desktop access. Test the actual embedded module using synthetic pixels.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Web.Script.Serialization;
using System.Collections.Generic;

class TestPipe17 {
    static int Main(){
        string home=Path.GetFullPath(@"build\AutoIM\Reader15");
        string scratch=Path.Combine(Path.GetTempPath(),"Polaris-pipe-"+Guid.NewGuid().ToString("N"));
        Environment.SetEnvironmentVariable("LOCALAPPDATA",scratch);
        Environment.SetEnvironmentVariable("POLARIS_LAB_OFFLINE","1");
        var type=Assembly.LoadFrom(Path.GetFullPath(@"build\Lab17\Core.exe")).GetType("StationDesktop");
        var method=type.GetMethod("LaunchModule",BindingFlags.Static|BindingFlags.NonPublic);
        using(var proc=(Process)method.Invoke(null,new object[]{home,"inspect17.py"})){
            var js=new JavaScriptSerializer();
            foreach(string item in new[]{"R3-pending","L25-label","E0-blank","D0-ready","V0-bubble","S28-search_box","F28-search_focus","Q28-result","R1-pending"}){
                var parts=item.Split('-');
                var packet=File.ReadAllBytes(Path.GetFullPath(@"build\Lab17\sample-"+parts[0]+".frame"));
                proc.StandardInput.BaseStream.Write(packet,0,packet.Length);
                proc.StandardInput.BaseStream.Flush();
                string line=proc.StandardOutput.ReadLine();
                if(line==null)return 1;
                var scan=js.Deserialize<Dictionary<string,object>>(line);
                Console.WriteLine("{0} {1} {2}",parts[0],scan["state"],line);
                if((string)scan["state"]!=parts[1])return 2;
                if(parts[0][0]=='R'){
                    proc.StandardInput.BaseStream.WriteByte(89);
                    proc.StandardInput.BaseStream.Flush();
                    var v=js.Deserialize<Dictionary<string,object>>(proc.StandardOutput.ReadLine());
                    Console.WriteLine("archive {0} group {1}",v["state"],v["group"]);
                    if((string)v["state"]!="observed"||(int)v["group"]!=parts[0][1]-'0')return 9;
                    continue;
                }
                int[] box=js.ConvertToType<int[]>(scan["guard"]);
                int x=(int)scan["x"],y=(int)scan["y"];
                if(x<box[0]||y<box[1]||x>=box[2]||y>=box[3])return 3;
            }
            proc.StandardInput.Close();
            return proc.WaitForExit(6000)?proc.ExitCode:4;
        }
    }
}
