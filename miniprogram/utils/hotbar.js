// Sample by elapsed time so dropped frames don't prolong the spin.
function spin(page,compass){
  clearInterval(page.spinTimer);
  const start=Date.now();
  page.spinTimer=setInterval(()=>{
    const t=Math.min(1,(Date.now()-start)/480);
    const frame=Math.floor(32*(1-(1-t)**1.35));
    const angle=compass?-14*Math.sin(4*Math.PI*t)*(1-t):360*(1-(1-t)**2);
    const patch={spinAngle:t===1?0:Math.round(angle)};
    if(compass)patch.compass=String((16+frame)%32).padStart(2,'0');
    page.setData(patch);
    if(t===1)clearInterval(page.spinTimer);
  },16);
}
module.exports={spin};
