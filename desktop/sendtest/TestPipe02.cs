// No desktop access. Test the actual embedded module using synthetic pixels.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Web.Script.Serialization;
using System.Collections.Generic;

class TestPipe02 {
    static int Main(){
        string home=Path.GetFullPath(@"build\AutoIM\Reader15");
        var type=Assembly.LoadFrom(Path.GetFullPath(@"build\Batch02.exe")).GetType("StationDesktop");
        var method=type.GetMethod("LaunchModule",BindingFlags.Static|BindingFlags.NonPublic);
        using(var proc=(Process)method.Invoke(null,new object[]{home,"inspect02.py"})){
            var js=new JavaScriptSerializer();
            foreach(string item in new[]{"L0-label","E0-blank","D0-ready","V0-bubble","S3-search_box","F3-search_focus","Q3-result"}){
                var parts=item.Split('-');
                var packet=File.ReadAllBytes(Path.GetFullPath(@"build\batch02-"+parts[0]+".frame"));
                proc.StandardInput.BaseStream.Write(packet,0,packet.Length);
                proc.StandardInput.BaseStream.Flush();
                string line=proc.StandardOutput.ReadLine();
                if(line==null)return 1;
                var scan=js.Deserialize<Dictionary<string,object>>(line);
                Console.WriteLine("{0} {1} {2}",parts[0],scan["state"],line);
                if((string)scan["state"]!=parts[1])return 2;
                int[] box=js.ConvertToType<int[]>(scan["guard"]);
                int x=(int)scan["x"],y=(int)scan["y"];
                if(x<box[0]||y<box[1]||x>=box[2]||y>=box[3])return 3;
            }
            proc.StandardInput.Close();
            return proc.WaitForExit(6000)?proc.ExitCode:4;
        }
    }
}
