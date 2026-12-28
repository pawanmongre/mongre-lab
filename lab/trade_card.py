"""Exit par HQ trade card (Template C — Trade Statement)."""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, numpy as np
from matplotlib.patches import FancyBboxPatch, Circle
from matplotlib.colors import LinearSegmentedColormap
DPI=200
def rbox(ax,x,y,w,h,fc,r=18,z=1,a=1,ec="none",lw=0):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle=f"round,pad=0,rounding_size={r}",fc=fc,ec=ec,lw=lw,zorder=z,alpha=a))
def T(ax,x,y,s,size=7,c="#fff",w="normal",ha="left",va="center"):
    ax.text(x,y,s,fontsize=size,color=c,fontweight=w,ha=ha,va=va,family="DejaVu Sans",zorder=8)
def canvas(W,H,bg):
    fig=plt.figure(figsize=(W/DPI,H/DPI),dpi=DPI); ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,W); ax.set_ylim(H,0); ax.axis("off"); fig.patch.set_facecolor(bg); return fig,ax
def grad(ax,x,y,w,h,c1,c2,r=24,z=1):
    im=ax.imshow(np.linspace(0,1,256).reshape(1,-1),extent=[x,x+w,y+h,y],cmap=LinearSegmentedColormap.from_list("g",[c1,c2]),aspect="auto",zorder=z)
    cl=FancyBboxPatch((x,y),w,h,boxstyle=f"round,pad=0,rounding_size={r}",fc="none",ec="none"); ax.add_patch(cl); im.set_clip_path(cl); return cl
REASON={"SL":"STOP-LOSS","TRAIL":"TRAIL AFTER TARGET","15:20":"DAY-END EXIT","MANUAL":"MANUAL EXIT (aapne khud)"}


def trade_card(path,d):
    d=dict(d); d["buy_tot"]=d["buy_chg"]["total"]
    d["conf_t"]=d.get("conf_t") or "-"; 
    if d.get("peak") is None: d["peak"]=max(d["entry"],d["exit"])
    if d.get("sl") is None: d["sl"]=round(d["entry"]*0.82,2)
    if d.get("conf_close") is None: d["conf_close"]=d["entry"]
    if d.get("prev_close") is None: d["prev_close"]=d["trig"]
    W,H=1080,1446; win=d["net"]>=0
    acc="#15803d" if win else "#be123c"; g1,g2=("#047857","#10b981") if win else ("#9f1239","#f43f5e")
    soft="#ecfdf5" if win else "#fff1f2"
    fig,ax=canvas(W,H,"#e9eef6")
    # shadow + card
    rbox(ax,46,50,W-80,H-90,"#0f172a",30,1,a=.06); rbox(ax,40,40,W-80,H-90,"#ffffff",30,2)
    # gradient header
    cl=grad(ax,40,40,W-80,250,g1,g2,30,z=2.5)
    for cx,cy,r,a in ((W-120,60,170,.10),(W-40,280,110,.08),(140,300,90,.06)):
        c=Circle((cx,cy),r,fc="#fff",alpha=a,zorder=2.6); ax.add_patch(c); c.set_clip_path(cl)
    ax.add_patch(Circle((104,104),32,fc="#ffffff",zorder=3)); T(ax,104,104,"M",9,g1,"bold","center")
    T(ax,152,92,"MONGRE LEVEL TRADER",6,"#fff","bold"); T(ax,152,122,f"Trade Statement · {d['mode']}",5.4,"#ffffffd9")
    T(ax,W-80,92,d["date"],6,"#fff","bold","right"); T(ax,W-80,122,f"Exit {d['exit_t'][:5]} IST",5.4,"#ffffffd9",ha="right")
    T(ax,80,195,f"{d['index']} {d['strike']} {d['cp']}",15,"#fff","bold")
    rbox(ax,80,232,250,40,"#ffffff",20,3,a=.22); T(ax,205,252,f"LEVEL  {d['trig']} → {d['tgt']}",5.8,"#fff","bold","center")
    st=("PROFIT" if win else "LOSS")+"  ·  "+REASON.get(d["why"],d["why"])
    pw=30+12.2*len(st); rbox(ax,W-80-pw,170,pw,56,"#ffffff",28,3); T(ax,W-80-pw/2,198,st,5.8,acc,"bold","center")
    # signal strip
    y=350
    rbox(ax,72,y-30,W-144,60,"#f5f3ff",14,3)
    rbox(ax,86,y-18,120,36,"#7c3aed",18,4); T(ax,146,y,"SIGNAL",5.4,"#fff","bold","center")
    if d.get("jump_from"):
        T(ax,226,y,f"5m candle {d['conf_t']} closed {d['conf_close']:.2f} ({d['jump_from']}) · late, LTP {d.get('sig_ltp') or 0:.2f} → level {d['trig']}",5.7,"#4c1d95")
    else:
        T(ax,226,y,f"5m candle {d['conf_t']} closed {d['conf_close']:.2f} above {d['trig']}   ·   prev close {d['prev_close']:.2f}",5.7,"#4c1d95")
    # orders table
    y=420
    for x,h,ha in [(240,"TIME","left"),(470,"PRICE","left"),(650,"QTY","left"),(W-90,"VALUE","right")]: T(ax,x,y,h,5.1,"#94a3b8","bold",ha)
    for j,(lab,arr,t,p,c,bg) in enumerate([("BUY","▲",d["entry_t"][:8],d["entry"],"#1d4ed8","#eff6ff"),("SELL","▼",d["exit_t"][:8],d["exit"],acc,soft)]):
        yy=480+j*84; rbox(ax,72,yy-34,W-144,68,bg,16,3)
        rbox(ax,88,yy-20,120,40,c,20,4); T(ax,148,yy,f"{arr} {lab}",5.8,"#fff","bold","center")
        T(ax,240,yy,t,6.6,"#0f172a"); T(ax,470,yy,f"{p:.2f}",7.4,"#0f172a","bold")
        T(ax,650,yy,f"{d['qty']}",6.6,"#0f172a"); T(ax,W-90,yy,f"₹ {p*d['qty']:,.2f}",6.8,"#0f172a","bold","right")
    T(ax,240,620,f"{d['lots']} lot × {d['lot']} qty   ·   points {d['exit']-d['entry']:+.2f}",5.5,"#64748b")
    # entry ke baad sabse upar (max favourable move)
    mfe=d["peak"]-d["entry"]; mfe_rs=mfe*d["qty"]; mfe_pct=mfe/d["entry"]*100 if d["entry"] else 0
    rbox(ax,72,790,W-144,96,"#fff7ed",16,3,ec="#fed7aa",lw=1.2)
    rbox(ax,88,812,150,52,"#d97706",26,4); T(ax,163,838,"▲ MAX HIGH",5.6,"#fff","bold","center")
    T(ax,262,822,f"Entry ke baad sabse upar {d['peak']:.2f}"+(f"  ({d['peak_t'][:5]})" if d.get('peak_t') else ""),6.2,"#7c2d12","bold")
    T(ax,262,858,f"{mfe:+.2f} pts · {'+' if mfe_rs>=0 else '-'}₹{abs(mfe_rs):,.2f} · {mfe_pct:+.2f}%",6.4,"#b45309","bold")
    # price ruler
    y=700; x0,x1=110,W-110
    lo=min(d["sl"],d["exit"])-2; hi=max(d["tgt"],d["peak"],d["exit"])+2
    X=lambda p:x0+(p-lo)/(hi-lo)*(x1-x0)
    rbox(ax,x0,y-7,x1-x0,14,"#e2e8f0",7,3)
    a,b=sorted([X(d["entry"]),X(d["exit"])]); rbox(ax,a,y-7,max(b-a,6),14,acc,7,4)
    pts=[(d["sl"],"SL","#e11d48"),(d["entry"],"Entry","#1d4ed8"),(d["tgt"],"Target","#16a34a"),(d["peak"],"High","#d97706"),(d["exit"],"Exit",acc)]
    for p,lab,c in pts:
        ax.add_patch(Circle((X(p),y),12,fc=c,ec="#fff",lw=2.5,zorder=6 if lab!="Exit" else 7))
    T(ax,x0,y-40,"PRICE MAP",5.0,"#94a3b8","bold")
    lx=x0; ly=y+48
    for p,lab,c in pts:
        ax.add_patch(Circle((lx+8,ly),7,fc=c,zorder=6)); s_=f"{lab} {p:.2f}"; T(ax,lx+22,ly,s_,5.1,"#334155","bold"); lx+=40+10.6*len(s_)
    # tiles
    ret=d["net"]/(d["entry_val"]+d["buy_tot"])*100
    tiles=[("GROSS P&L",f"{d['gross']:+,.2f}",acc,"#f8fafc"),("CHARGES",f"− {d['chg']:,.2f}","#b45309","#fffbeb"),("RETURN",f"{ret:+.2f}%",acc,"#f8fafc")]
    tw=(W-144-2*20)/3
    for i,(l,v,c,bg) in enumerate(tiles):
        x=72+i*(tw+20); rbox(ax,x,916,tw,130,bg,18,3,ec="#e2e8f0",lw=1.2)
        T(ax,x+tw/2,956,l,5.2,"#64748b","bold","center"); T(ax,x+tw/2,1006,v,9.5,c,"bold","center")
    # net banner
    grad(ax,72,1076,W-144,160,g1,g2,22,z=3)
    T(ax,112,1131,"NET P&L",7.2,"#ffffffdd","bold"); T(ax,112,1181,"after all charges",5.4,"#ffffffcc")
    T(ax,W-112,1156,("+ " if win else "− ")+f"₹ {abs(d['net']):,.2f}",17,"#fff","bold","right")
    T(ax,W/2,1296,"Charges as per Angel One (Options): brokerage ₹20/order · STT 0.15% sell · exchange · GST 18% · stamp · SEBI",4.8,"#94a3b8",ha="center")
    T(ax,W/2,1331,("Paper trade · real market data · virtual fund" if d["mode"] != "LIVE" else "Live trade · Angel One"),4.8,"#94a3b8",ha="center")
    fig.savefig(path,dpi=DPI,facecolor="#e9eef6",pil_kwargs={"quality":95}); plt.close(fig)
    return path
