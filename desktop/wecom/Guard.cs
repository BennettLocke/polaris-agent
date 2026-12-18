using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using System.Linq;

static class Guard {
 public const string Group="北极星测试群";
 public static bool ContentWindow(string windowClass) {return windowClass!="PerryShadowWnd";}
 public static string Tight(string s) {
    return Regex.Replace((s??"").Normalize(NormalizationForm.FormKC),@"\s+","");
 }
 public static bool Title(string s) {
    return Regex.IsMatch(Tight(s),@"^北极星测试群(?:\([0-9]{1,5}\))?$");
 }
 public static int Test(string s) {
    var m=Regex.Match(Tight(s),@"^北极星只读测试([0-9]{2})$");
    return m.Success?int.Parse(m.Groups[1].Value):0;
 }
}

// Never dispatch a message. Recent visible OCR lines live only in memory.
sealed class Watch {
 long window;
 string[] previous,candidate;
 public bool Bound {get;private set;}
 public string[] Visible {get{return previous??new string[0];}}
 public void Clear() {window=0;previous=candidate=null;Bound=false;}
 public List<string> Sample(long id,bool valid,string[] input) {
    var added=new List<string>();
    if(id!=window || !valid)Clear();
    if(!valid || id==0)return added;
    window=id;
    var sample=input.Where(x=>!String.IsNullOrWhiteSpace(x)).Take(100).ToArray();
    if(sample.Length==0){Clear();return added;}
    if(candidate==null||!candidate.SequenceEqual(sample)){candidate=sample;return added;}
    if(!Bound) {
        if(sample.Any(s=>Guard.Test(s)==1)){Bound=true;previous=sample;}
        return added;
    }
    if(previous.SequenceEqual(sample))return added;
    // Re-anchor on an unbroken overlap. Never claim a history jump was incoming.
    int n=Math.Min(previous.Length,sample.Length);
    while(n>0 && !previous.Skip(previous.Length-n).SequenceEqual(sample.Take(n)))n--;
    if(n==0){Clear();return added;}
    previous=sample;
    added.AddRange(sample.Skip(n));
    return added;
 }
}
