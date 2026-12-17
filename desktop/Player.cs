using System;
using System.Drawing;
using System.IO;
using System.Diagnostics;
using System.Net;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
class Player : Form {
 readonly bool smoke;
 readonly string proof=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"..","evidence","desktop-smoke.txt");
 const string SourcePort="18182";
 static string HomeUrl="http://127.0.0.1:"+SourcePort+"/";
 bool invalidSmokePort;
 WebView2 web=new WebView2();
 readonly Label info=new Label { Text="正在连接本地服务…",Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter };
 readonly Button retry=new Button { Text="重新连接", Height=40, Width=140, Visible=false, FlatStyle=FlatStyle.Flat };
 protected override bool ShowWithoutActivation { get { return smoke; } }
 readonly string root=SourceRoot();
 static string SourceRoot(){
   var parent=Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,".."));
   if(File.Exists(Path.Combine(parent,"atlas","server.py")))return parent;
   return Path.GetFullPath(Path.Combine(parent,".."));
 }
 Player(bool test){
   smoke=test;
   if(smoke){
     ShowInTaskbar=false;
     Opacity=0;
     Directory.CreateDirectory(Path.GetDirectoryName(proof));
     int port;
     if(int.TryParse(Environment.GetEnvironmentVariable("ATLAS_DESKTOP_SMOKE_PORT"),out port) && port>0 && port<65536)
       HomeUrl="http://127.0.0.1:"+port+"/";
     else invalidSmokePort=!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("ATLAS_DESKTOP_SMOKE_PORT"));
   }
   Text="方块工坊 · Block Atlas";
   ClientSize=new Size(1320,860);
   MinimumSize=new Size(760,540);
   StartPosition=FormStartPosition.CenterScreen;
   BackColor=Color.FromArgb(22,25,28);
   ForeColor=Color.FromArgb(250,249,241);
   Font=new Font("Microsoft YaHei UI",10);
   var panel=new Panel { Size=new Size(480,300), BackColor=Color.FromArgb(34,39,44) };
   var art=Path.Combine(root,"frontend","vanilla","block","crafting_table_front.png");
   var badge=new PictureBox { Size=new Size(64,64), Location=new Point(208,28) };
   if(File.Exists(art)){
     using(var tile=Image.FromFile(art))
     using(var canvas=Graphics.FromImage(badge.Image=new Bitmap(64,64))){
       canvas.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
       canvas.PixelOffsetMode=System.Drawing.Drawing2D.PixelOffsetMode.Half;
       canvas.DrawImage(tile,new Rectangle(0,0,64,64));
     }
     badge.Disposed+=(s,e)=>badge.Image.Dispose();
   }
   var title=new Label { Text="方块工坊", Font=new Font(Font.FontFamily,18,FontStyle.Bold),
     TextAlign=ContentAlignment.MiddleCenter, Location=new Point(10,98), Size=new Size(460,46) };
   var textPanel=new Panel { Location=new Point(20,144), Size=new Size(440,76) };
   textPanel.Controls.Add(info);
   info.ForeColor=Color.FromArgb(193,202,207);
   retry.Location=new Point(170,228);
   retry.BackColor=Color.FromArgb(80,130,49);
   retry.FlatAppearance.BorderColor=Color.FromArgb(135,177,94);
   retry.Click+=async(s,e)=>{
     retry.Visible=false;
     info.Text="正在连接本地服务…";
     web.Dispose();
     web=new WebView2();
     await Boot();
   };
   AcceptButton=retry;
   panel.Controls.AddRange(new Control[]{badge,title,textPanel,retry});
   Controls.Add(panel);
   panel.Location=new Point((ClientSize.Width-panel.Width)/2,(ClientSize.Height-panel.Height)/2);
   panel.Anchor=AnchorStyles.None;
   Shown+=async(s,e)=>await Boot();
 }
 async Task<bool> Ready(){try{using(var client=new WebClient()){var html=await client.DownloadStringTaskAsync(HomeUrl);return html.Contains("Block Atlas")||html.Contains("/static/js/app.js")||html.Contains("/ui/");}}catch{return false;}}
 Process Run(string file,string args){return Process.Start(new ProcessStartInfo(file,args){UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=root});}
 async Task Boot(){try{
 if(invalidSmokePort)throw new Exception("Invalid ATLAS_DESKTOP_SMOKE_PORT (1-65535)");
 if(!await Ready()){
 if(smoke && !string.IsNullOrEmpty(Environment.GetEnvironmentVariable("ATLAS_DESKTOP_SMOKE_PORT")))throw new Exception("测试服务未启动");
 var py=Path.Combine(root,".venv","Scripts","python.exe");if(!File.Exists(py))throw new Exception("首次使用请运行 start.cmd 安装依赖，再打开播放器。");
 info.Text="正在初始化资源库…";
 var mode=Environment.GetEnvironmentVariable("ATLAS_MODE");
 if(string.IsNullOrEmpty(mode)||mode=="standalone")
 using(var seed=Run(py,"-m scripts.seed")){await Task.Run(()=>seed.WaitForExit());if(seed.ExitCode!=0)throw new Exception("数据库初始化失败，请运行 start.cmd 查看原因。");}
 Run(py,"-m uvicorn atlas.server:app --host 127.0.0.1 --port "+SourcePort);for(int i=0;i<30&&!await Ready();i++)await Task.Delay(350);if(!await Ready())throw new Exception("本地服务未启动，请检查端口 "+SourcePort+"。");}
 info.Text="正在载入玩家界面…";
 web.DefaultBackgroundColor=BackColor;
 string profile=smoke?Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"SmokeProfile"):Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"BlockAtlas","Player");
 var env=await CoreWebView2Environment.CreateAsync(null,profile,null);web.Dock=DockStyle.Fill;Controls.Add(web);web.BringToFront();await web.EnsureCoreWebView2Async(env);
 web.CoreWebView2.Settings.IsStatusBarEnabled=false;
 web.CoreWebView2.NewWindowRequested+=(s,e)=>{e.Handled=true;OpenExternal(e.Uri);};
 web.CoreWebView2.NavigationStarting+=(s,e)=>{if(!e.Uri.StartsWith(HomeUrl,StringComparison.OrdinalIgnoreCase)){e.Cancel=true;OpenExternal(e.Uri);}};
 if(smoke){web.CoreWebView2.NavigationCompleted+=async(s,e)=>{try{if(!e.IsSuccess)throw new Exception(e.WebErrorStatus.ToString());for(int n=0;n<50;n++){var found=await web.CoreWebView2.ExecuteScriptAsync("Boolean(document.querySelector('#username,.sidebar'))");if(found=="true"){File.WriteAllText(proof,"PASS: WinForms WebView2 created, page loaded, application UI rendered.");Environment.ExitCode=0;Close();return;}await Task.Delay(100);}throw new Exception("App did not render");}catch(Exception err){File.WriteAllText(proof,err.ToString());Environment.ExitCode=3;Close();}};}
 web.CoreWebView2.Navigate(HomeUrl);
 }catch(Exception ex){if(smoke){File.WriteAllText(proof,ex.ToString());Environment.ExitCode=3;Close();return;}
 web.Visible=false;
 info.Text="连接失败\n"+ex.Message;
 retry.Visible=true;
 retry.Focus();
 }}
 static void OpenExternal(string url){Uri u;if(Uri.TryCreate(url,UriKind.Absolute,out u)&&(u.Scheme=="https"||url.StartsWith(HomeUrl))) Process.Start(new ProcessStartInfo(u.AbsoluteUri){UseShellExecute=true});}
 [STAThread] static void Main(string[] args){Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);Application.Run(new Player(args.Length==1 && args[0]=="--smoke-test"));}
}
