// Frida built-in Java runtime environment
'use strict';
// LOGIN-FREE genuine-app AdMob driver. Builds + loads a rewarded ad directly via the
// SDK (no app login, no account, no Xem QC UI, no r7.i seed), sets SSV userId to the
// target account, shows + earns headlessly, returns response_id.
var AD_UNIT = "ca-app-pub-5175493256284879/2725770729";
var ID = { android_id:"", gaid:"", app_set_id:"", s_device_id:"", installation_id:"", photon_device_id:"", push_device_id:"", model:"", brand:"" };
var SSV_UID = "";
var UAGENT = "";   // raw device User-Agent; SSV customData carries it Base64(NO_WRAP), matching the genuine app

function _detUuid(seed){
  var s = "" + (seed || "onyx");
  function h32(str, init){
    var h = init >>> 0;
    for(var i = 0; i < str.length; i++){
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619) >>> 0;
    }
    return ("00000000" + (h >>> 0).toString(16)).slice(-8);
  }
  var p1 = h32(s + "|1", 2166136261);
  var p2 = h32(s + "|2", 2654435761);
  var p3 = h32(s + "|3", 1013904223);
  var p4 = h32(s + "|4", 374761393);
  var v4 = "4" + p2.slice(5, 8);
  var yNib = ((parseInt(p3.charAt(0), 16) & 3) | 8).toString(16);
  var clk = yNib + p3.slice(1, 4);
  return (p1 + "-" + p2.slice(0, 4) + "-" + v4 + "-" + clk + "-" + p3.slice(4, 8) + p4).toLowerCase();
}

function _parseUaModelBrand(ua){
  var out = { model:"", brand:"" };
  if(!ua) return out;
  var m = ("" + ua).match(/\(([^;()]+);\s*Android\s+[^;()]+;\s*[^;()]+;\s*([^;()]+);/);
  if(m){ out.model = ("" + m[1]).trim(); out.brand = ("" + m[2]).trim().toUpperCase(); }
  return out;
}
var pend = { seq:-1, phase:"idle", rid:"", adapter:"", earned:false, failed:0 };
var MyListener = null;
var zzcdnHooked = false;
var seen = {};
function once(k){ if(seen[k])return false; seen[k]=1; return true; }
function appCtx(){ return Java.use("android.app.ActivityThread").currentApplication(); }
// Resolve a class even when it lives in a child classloader (Facebook/Meta adapter classes
// are in assets/audience_network/classes*.dex, loaded by a DexClassLoader -> Java.use fails).
function useAny(name){
  try{ return Java.use(name); }catch(e){}
  var res=null;
  try{ Java.enumerateClassLoaders({ onMatch:function(ldr){ if(res)return; try{ res=Java.ClassFactory.get(ldr).use(name); }catch(e){} }, onComplete:function(){} }); }catch(e){}
  return res;
}

// ---- identity pin (GAID/android_id/app_set_id) ----
function installIdentity(){
  try{ var SS=Java.use("android.provider.Settings$Secure");
    SS.getString.overload("android.content.ContentResolver","java.lang.String").implementation=function(r,name){
      if(ID.android_id && name!==null && name.toString()==="android_id") return ID.android_id;
      return this.getString(r,name); };
  }catch(e){}
  try{ var BP=Java.use("android.os.BinderProxy");
    BP.transact.implementation=function(code,data,reply,flags){
      var desc=null; try{desc=this.getInterfaceDescriptor();}catch(e){}
      if(ID.gaid && desc && desc.indexOf("AdvertisingId")!==-1){
        if(code===1 && reply){ try{ reply.setDataPosition(0); reply.writeInt(0); reply.writeString(ID.gaid); reply.setDataPosition(0); if(once("gb"))send({t:"PIN_HIT",k:"gaid-binder"}); return true; }catch(e1){} }
        else if(code===2 && reply){ try{ reply.setDataPosition(0); reply.writeInt(0); reply.writeInt(0); reply.setDataPosition(0); return true; }catch(e2){} }
      }
      return this.transact(code,data,reply,flags); };
  }catch(e){}
  var tries=0; var iv=setInterval(function(){ tries++; var done=false;
    Java.perform(function(){
      try{ var AIC=Java.use("com.google.android.gms.ads.identifier.AdvertisingIdClient");
        var AII=Java.use("com.google.android.gms.ads.identifier.AdvertisingIdClient$Info");
        AIC.getAdvertisingIdInfo.overload("android.content.Context").implementation=function(ctx){ return ID.gaid?AII.$new(ID.gaid,false):this.getAdvertisingIdInfo(ctx); };
        AII.getId.overload().implementation=function(){ return ID.gaid||this.getId(); };
        AII.isLimitAdTrackingEnabled.overload().implementation=function(){ return false; };
        done=true; }catch(e){}
      try{ var AS=Java.use("com.google.android.gms.appset.AppSetIdInfo"); AS.getId.overload().implementation=function(){ return ID.app_set_id||this.getId(); }; }catch(e){}
    });
    if(done||tries>200){ clearInterval(iv); }
  },100);
  // Isolate UUIDPrefs (s_device_id), SConfig (INSTALLATION_ID), and residual logged-in UID in SharedPreferences + MAT2 SQLite
  try{
    var SPI=Java.use("android.app.SharedPreferencesImpl");
    var oGS=SPI.getString.overload("java.lang.String","java.lang.String");
    oGS.implementation=function(key, defVal){
      var val=oGS.call(this, key, defVal);
      if(key===null) return val;
      var k=""+key;
      if(ID.s_device_id && (k==="s_device_id" || (k==="uuid" && val && (""+val).length===36 && (""+val).indexOf("-")!==-1))){
        return ID.s_device_id;
      }
      if(ID.installation_id && k==="INSTALLATION_ID"){
        return ID.installation_id;
      }
      if(ID.photon_device_id && k==="p_device_id"){
        var vStr = val ? (""+val) : "";
        if(vStr.indexOf("-")!==-1 || vStr.length===36) return ID.photon_device_id;
        return ID.push_device_id || ID.photon_device_id;
      }
      if(ID.android_id && (k==="android_id" || k==="androidId")){
        return ID.android_id;
      }
      if(SSV_UID && (k==="uid" || k==="chat_user_id" || k==="userId" || k==="chatUserId")){
        return SSV_UID;
      }
      if(SSV_UID && (k==="SESSIONID" || k==="session_id" || k==="sessionId" || k==="userInfo" || k==="user_info" || k==="testData" || k==="testData2")){
        return defVal;
      }
      return val;
    };
  }catch(e){}
  try{
    var SQL=Java.use("android.database.sqlite.SQLiteDatabase");
    var oIns=SQL.insertWithOnConflict.overload("java.lang.String","java.lang.String","android.content.ContentValues","int");
    oIns.implementation=function(tbl, nullCol, cv, alg){
      try{
        if(tbl && (""+tbl)==="event" && cv!==null && cv.containsKey("s_device_id")){
          if(ID.s_device_id) cv.put("s_device_id", ID.s_device_id);
          if(ID.android_id) cv.put("device_id", ID.android_id);
          if(SSV_UID) cv.put("user_id", SSV_UID);
          if(ID.model) cv.put("device_model", ID.model);
          if(ID.brand) cv.put("device_brand", ID.brand);
        }
      }catch(e1){}
      return oIns.call(this, tbl, nullCol, cv, alg);
    };
  }catch(e){}
}

function installKeepAlive(){
  try{ var V=Java.use("android.view.View");
    V.hasWindowFocus.implementation=function(){ return true; };
    V.getWindowVisibility.implementation=function(){ return 0; };
  }catch(e){}
  ["com.google.android.gms.ads.AdActivity","com.facebook.ads.AudienceNetworkActivity"].forEach(function(acn){
    try{ var A=Java.use(acn); var Base=Java.use("android.app.Activity");
      try{ A.onPause.implementation=function(){ Base.onPause.call(this); }; }catch(e){}
      try{ A.onStop.implementation=function(){ Base.onStop.call(this); }; }catch(e){}
    }catch(e){}
  });
  try{ var WV=Java.use("android.webkit.WebView"); try{ WV.onPause.implementation=function(){}; }catch(e){} try{ WV.pauseTimers.implementation=function(){}; }catch(e){} }catch(e){}
  try{ var zzm=Java.use("com.google.android.gms.ads.internal.overlay.zzm"); ["zzo","zzu","zzv"].forEach(function(mn){ try{ zzm[mn].implementation=function(){}; }catch(e){} }); }catch(e){}
  try{ var H=Java.use("android.os.Handler"); var pd=H.postDelayed.overload("java.lang.Runnable","long");
    pd.implementation=function(r,d){ var n=-1; try{ n=parseInt(""+d,10); }catch(e){} if(n===1200){ return pd.call(this,r,10000); } return pd.call(this,r,d); };
  }catch(e){}
  try{ var MP=Java.use("android.media.MediaPlayer"); MP.pause.implementation=function(){}; }catch(e){}
}

function installCodecSafety(){
  try{ var MC=Java.use("android.media.MediaCodec"); var IOE=Java.use("java.io.IOException");
    var swCache={};
    var mimeOf=function(x){ var l=(""+x).toLowerCase();
      if(l.indexOf("hevc")!==-1||l.indexOf("h265")!==-1)return"video/hevc";
      if(l.indexOf("avc")!==-1||l.indexOf("h264")!==-1)return"video/avc";
      if(l.indexOf("vp9")!==-1)return"video/x-vnd.on2.vp9"; if(l.indexOf("vp8")!==-1)return"video/x-vnd.on2.vp8";
      if(l.indexOf("av01")!==-1||l.indexOf("av1")!==-1)return"video/av01"; if(l.indexOf("mpeg4")!==-1||l.indexOf("mp4v")!==-1)return"video/mp4v-es"; return null; };
    var findSw=function(mime){ if(Object.prototype.hasOwnProperty.call(swCache,mime))return swCache[mime]; var found=null;
      try{ var MCL=Java.use("android.media.MediaCodecList"); var list=MCL.$new(MCL.ALL_CODECS.value); var infos=list.getCodecInfos();
        for(var i=0;i<infos.length&&!found;i++){ var info=infos[i]; try{ if(info.isEncoder())continue; var dl=(""+info.getName()).toLowerCase();
          var isSw=dl.indexOf("c2.android")!==-1||dl.indexOf("omx.google")!==-1||dl.indexOf("google")!==-1;
          if(!isSw)continue;
          var types=info.getSupportedTypes(); for(var j=0;j<types.length;j++){ if((""+types[j]).toLowerCase()===mime){ found=""+info.getName(); break; } } }catch(e){} } }catch(e){}
      if(!found&&mime==="video/avc"){ found="c2.android.avc.decoder"; }
      swCache[mime]=found; return found; };
    var oCBN=MC.createByCodecName;
    MC.createByCodecName.implementation=function(name){ var nm=name?(""+name):""; var low=nm.toLowerCase();
      if(low.indexOf("c2.android")!==-1||low.indexOf("omx.google")!==-1||low.indexOf("google")!==-1) return oCBN.call(this,name);
      var mime=mimeOf(nm);
      if(mime==="video/hevc"||low.indexOf("dolby")!==-1){ throw IOE.$new("HEVC disabled on emulator"); }
      if(mime){ var sw=findSw(mime); if(sw&&sw.toLowerCase()!==low){ try{ return oCBN.call(this,sw); }catch(e){} } }
      return oCBN.call(this,name); };
    if(MC.createDecoderByType){
      var oCDBT=MC.createDecoderByType;
      MC.createDecoderByType.implementation=function(type){
        var tp=type?(""+type):""; var low=tp.toLowerCase();
        if(low.indexOf("hevc")!==-1||low.indexOf("h265")!==-1||low.indexOf("dolby")!==-1){
          throw IOE.$new("HEVC/Dolby disabled on emulator");
        }
        var sw=findSw(low);
        if(sw){
          try{ return oCBN.call(this,sw); }catch(e){}
        }
        return oCDBT.call(this,type);
      };
    }
  }catch(e){ send({t:"E",m:"codec:"+(""+e).slice(0,60)}); }
  try{ var MCI=Java.use("android.media.MediaCodecInfo"); var oGST=MCI.getSupportedTypes;
    MCI.getSupportedTypes.implementation=function(){ var types=oGST.call(this);
      try{ var kept=[]; for(var i=0;i<types.length;i++){ var t=(""+types[i]).toLowerCase();
        if(t.indexOf("hevc")===-1&&t.indexOf("dolby-vision")===-1&&t.indexOf("dolby.vision")===-1) kept.push(types[i]); }
        if(kept.length!==types.length) return Java.array("java.lang.String",kept); }catch(e){} return types; };
  }catch(e){}
}

function finishActivityLater(clsName, ms){ setTimeout(function(){ Java.perform(function(){ try{ Java.choose(clsName,{ onMatch:function(a){ var ra=Java.retain(a); Java.scheduleOnMainThread(function(){ try{ if(!ra.isFinishing()) ra.finish(); }catch(e){} }); }, onComplete:function(){} }); }catch(e){} }); }, ms||1200); }

function installMediationComplete(){
  var st={mint:false,mbh:false,fb:false}; var tries=0;
  var iv=setInterval(function(){ tries++; Java.perform(function(){
    // --- Mintegral (main classloader): force reward(isCompleteView=true) + auto-dismiss ---
    if(!st.mint){ try{ var MR=Java.use("com.google.ads.mediation.mintegral.mediation.MintegralRewardedAd"); var RI=Java.use("com.mbridge.msdk.out.RewardInfo");
      var doneMap={},vidMap={},closeMap={};
      var cm=function(inst,ids,key,trig){ if(doneMap[key])return; doneMap[key]=true; if(!closeMap[key]){ try{ inst.onAdClose(ids, RI.$new(true,0)); send({t:"MED",m:"mint.forceClose:"+trig}); }catch(e){} } finishActivityLater("com.mbridge.msdk.reward.player.MBRewardVideoActivity",1200); };
      var oClose=MR.onAdClose; MR.onAdClose.implementation=function(ids,ri){ var key=""+this.hashCode(); if(closeMap[key])return; closeMap[key]=true; var fri=ri; try{ if(!fri||!fri.isCompleteView()){ fri=RI.$new(true,0); } }catch(e){} send({t:"MED",m:"mint.onAdClose"}); return oClose.call(this,ids,fri); };
      var oVid=MR.onVideoComplete; MR.onVideoComplete.implementation=function(ids){ var key=""+this.hashCode(); vidMap[key]=true; send({t:"MED",m:"mint.onVideoComplete"}); oVid.call(this,ids); var s=Java.retain(this),ir=ids?Java.retain(ids):null; setTimeout(function(){ Java.perform(function(){ cm(s,ir,key,"vid"); }); },1500); };
      var oEnd=MR.onEndcardShow; MR.onEndcardShow.implementation=function(ids){ var key=""+this.hashCode(); send({t:"MED",m:"mint.onEndcardShow"}); oEnd.call(this,ids); if(vidMap[key]||doneMap[key])return; var s=Java.retain(this),ir=ids?Java.retain(ids):null; setTimeout(function(){ Java.perform(function(){ cm(s,ir,key,"endcard18s"); }); },18000); };
      st.mint=true; send({t:"MED",m:"mint.hooked"}); }catch(e){} }
    // MBRewardVideoActivity keep-alive only. DO NOT force isReady/isBidReady=true (that makes the
    // waterfall pick a stalling Mintegral over a completing network — the earlier reliability bug).
    if(!st.mbh){ try{ var Base=Java.use("android.app.Activity"); var MBA=Java.use("com.mbridge.msdk.reward.player.MBRewardVideoActivity"); try{ MBA.onPause.implementation=function(){ Base.onPause.call(this); }; }catch(e){} try{ MBA.onStop.implementation=function(){ Base.onStop.call(this); }; }catch(e){} st.mbh=true; }catch(e){} }
    // --- Facebook/Meta (child classloader -> useAny): auto-finish on video complete ---
    if(!st.fb){ try{ var FB=useAny("com.google.ads.mediation.facebook.FacebookRewardedAd"); if(FB){ var oFb=FB.onRewardedVideoCompleted; FB.onRewardedVideoCompleted.implementation=function(){ send({t:"MED",m:"fb.onRewardedVideoCompleted"}); oFb.call(this); finishActivityLater("com.facebook.ads.AudienceNetworkActivity",1200); }; st.fb=true; send({t:"MED",m:"fb.hooked"}); } }catch(e){ send({t:"MED",m:"fb.err:"+(""+e).slice(0,50)}); } }
  }); if((st.mint&&st.mbh&&st.fb)||tries>1500){ clearInterval(iv); } }, 200);
}

function makeListener(){ try{ var W=Java.use("u6.w"); MyListener=Java.registerClass({ name:"com.svy.LfRwL", implements:[W], methods:{ onUserEarnedReward:function(item){ var amt=0; try{amt=item.a();}catch(e){} pend.earned=true; send({t:"EARNED", seq:pend.seq, amount:amt}); } } }); }catch(e){ send({t:"E",m:"listener:"+(""+e).slice(0,100)}); } }

// FullScreenContentCallback (u6.n) — the genuine app sets one on every rewarded ad (decompile:
// RewardedAd.setFullScreenContentCallback(u6.n) before show). We were missing it. Set it so the
// show lifecycle matches the app, and so onAdFailedToShowFullScreenContent (e.g. Code 3900) fails
// the watch FAST (-> SHOW_ERR -> retry) instead of hanging to earn_timeout.
var FSCC_CLASS = null; // null=not built, false=build failed, else=class
function makeFscc(){
  if(FSCC_CLASS !== null) return FSCC_CLASS;
  try{
    var Base=Java.use("u6.n");
    FSCC_CLASS=Java.registerClass({ name:"com.svy.LfFscc", superClass:Base, methods:{
      onAdShowedFullScreenContent:function(){ send({t:"FSCC",e:"shown",seq:pend.seq}); },
      onAdImpression:function(){ send({t:"FSCC",e:"impression",seq:pend.seq}); },
      onAdClicked:function(){},
      onAdDismissedFullScreenContent:function(){ send({t:"FSCC",e:"dismissed",seq:pend.seq}); },
      onAdFailedToShowFullScreenContent:function(err){ send({t:"SHOW_ERR", seq:pend.seq, e:"fscc:show-failed"}); }
    } });
    send({t:"FSCC_READY"});
  }catch(e){ FSCC_CLASS=false; send({t:"E",m:"fscc:"+(""+e).slice(0,100)}); }
  return FSCC_CLASS;
}

var _AD_ACTS = [
  "com.google.android.gms.ads.AdActivity",
  "com.facebook.ads.AudienceNetworkActivity",
  "com.mbridge.msdk.reward.player.MBRewardVideoActivity"
];
function _isAdAct(a){ try{ var n=""+a.getClass().getName(); for(var i=0;i<_AD_ACTS.length;i++){ if(n===_AD_ACTS[i]) return true; } }catch(e){} return false; }
function _listActivitiesFromThread(){
  var out=[];
  try{
    var AT=Java.use("android.app.ActivityThread");
    var cur=AT.currentActivityThread();
    if(!cur) return out;
    var f=cur.getClass().getDeclaredField("mActivities");
    f.setAccessible(true);
    var map=f.get(cur);
    if(!map) return out;
    var ActivityCls=Java.use("android.app.Activity");
    var vals=Java.use("java.util.Map").values.call(map).toArray();
    for(var i=0;i<vals.length;i++){
      try{
        var rec=vals[i];
        if(!rec) continue;
        var af=rec.getClass().getDeclaredField("activity");
        af.setAccessible(true);
        var actObj=af.get(rec);
        if(!actObj) continue;
        var act=Java.cast(actObj, ActivityCls);
        if(!act.isFinishing()) out.push(act);
      }catch(e){}
    }
  }catch(e){}
  return out;
}
function finishAdActivities(){
  var acts=_listActivitiesFromThread();
  for(var i=0;i<acts.length;i++){
    if(_isAdAct(acts[i])){
      (function(a){
        var ra=Java.retain(a);
        Java.scheduleOnMainThread(function(){ try{ if(!ra.isFinishing()) ra.finish(); }catch(e){} });
      })(acts[i]);
    }
  }
  _AD_ACTS.forEach(function(cn){
    try{ Java.choose(cn,{ onMatch:function(a){ var ra=Java.retain(a); Java.scheduleOnMainThread(function(){ try{ if(!ra.isFinishing()) ra.finish(); }catch(e){} }); }, onComplete:function(){} }); }catch(e){}
  });
}
function currentActivity(){
  var host=null, any=null;
  var acts=_listActivitiesFromThread();
  for(var i=0;i<acts.length;i++){
    try{
      var a=acts[i];
      if(a.isFinishing()) continue;
      if(!any) any=a;
      if(!host && !_isAdAct(a)) host=a;
    }catch(e){}
  }
  if(host || any) return host || any;
  Java.choose("android.app.Activity",{
    onMatch:function(a){ try{ if(a.isFinishing()) return; if(!any) any=a; if(!host && !_isAdAct(a)) host=a; }catch(e){} },
    onComplete:function(){}
  });
  return host || any;
}
function readInfo(ad){ var out={rid:"",adapter:""}; try{ var Z=Java.use("com.google.android.gms.internal.ads.zzcdj"); var a=Java.cast(ad,Z); var x=a.getResponseInfo();
  if(x!==null){ var ts=""; try{ ts=""+x.toString(); }catch(e){}
    var m=ts.match(/"Response ID":\s*"([^"]+)"/); if(m && m[1]!=="null") out.rid=m[1];
    var ma=ts.match(/"Mediation Adapter Class Name":\s*"([^"]*)"/); if(ma) out.adapter=ma[1].split('.').pop();
  } }catch(e){} return out; }

// Build ServerSideVerificationOptions (r7.f) with userId=account + customData, via
// the builder then reflection-overwrite of fields a(userId) / b(customData JSON).
function buildSSV(rid){
  try{ var opts=Java.use("r7.f$a").$new().a();
    var S=Java.use("java.lang.String");
    // Match the genuine app (pp.e$b.a) EXACTLY: customData JSON = {responseId, uid, uagent},
    // uagent = Base64.NO_WRAP of the device User-Agent. Without uagent the Momo backend
    // leaves watchVideoResult 'pending' ("Server Momo chưa xác nhận cộng thưởng").
    var uaB64="";
    try{ var B64=Java.use("android.util.Base64"); uaB64=""+B64.encodeToString(S.$new(UAGENT).getBytes("UTF-8"), 2 /*NO_WRAP*/); }catch(e){ send({t:"E",m:"uab64:"+(""+e).slice(0,60)}); }
    var custom='{"responseId":"'+rid+'","uid":"'+SSV_UID+'","uagent":"'+uaB64+'"}';
    var fs=Java.use("java.lang.Object").getClass.call(opts).getDeclaredFields();
    for(var i=0;i<fs.length;i++){ var f=fs[i]; if(f.getType().getName()!=="java.lang.String")continue; f.setAccessible(true);
      if(f.getName()==="a") f.set(opts,S.$new(SSV_UID)); else if(f.getName()==="b") f.set(opts,S.$new(custom)); }
    return opts;
  }catch(e){ send({t:"E",m:"buildssv:"+(""+e).slice(0,90)}); return null; }
}

// Block the rewarded ad from navigating to Google Play / market:// mid-watch. App-install
// AdMob creatives auto-open the Store (UnauthenticatedMainActivity) BEFORE the reward fires,
// which backgrounds the app ("shown but not earned") and destabilizes frida. Dropping those
// intents keeps the ad in AdActivity so the video completes headless -> onUserEarnedReward.
function installNavBlock(){
  try{
    var isStore=function(intent){ try{
      var pkg=null; try{ pkg=""+intent.getPackage(); }catch(e){}
      var comp=null; try{ var c=intent.getComponent(); if(c!==null) comp=""+c.getPackageName(); }catch(e){}
      var data=null; try{ var d=intent.getData(); if(d!==null) data=""+d.toString(); }catch(e){}
      if(pkg!==null && pkg.indexOf("vending")!==-1) return true;
      if(comp!==null && comp.indexOf("vending")!==-1) return true;
      if(data!==null && (data.indexOf("market:")!==-1 || data.indexOf("play.google")!==-1)) return true;
    }catch(e){} return false; };
    ["android.content.ContextWrapper","android.app.Activity"].forEach(function(cn){
      try{ var C=Java.use(cn);
        try{ C.startActivity.overload("android.content.Intent").implementation=function(i){ if(isStore(i)){ send({t:"NAV_BLOCKED"}); return; } return this.startActivity(i); }; }catch(e){}
        try{ C.startActivity.overload("android.content.Intent","android.os.Bundle").implementation=function(i,b){ if(isStore(i)){ send({t:"NAV_BLOCKED"}); return; } return this.startActivity(i,b); }; }catch(e){}
      }catch(e){}
    });
    send({t:"NAVBLK_SET"});
  }catch(e){ send({t:"E",m:"navblk:"+(""+e).slice(0,70)}); }
}

// lazily hook the SDK's concrete load-result callback for freq-cap/fail codes
function ensureZzcdnHook(){ if(zzcdnHooked) return; try{ var CN=Java.use("com.google.android.gms.internal.ads.zzcdn");
  try{ CN.zzf.implementation=function(code){ if(pend.phase==="loading"){ pend.failed=(code===undefined?-1:code); } return this.zzf(code); }; }catch(e){}
  zzcdnHooked=true; }catch(e){} }

var R7D_CB = null;
function makeLoadCb(){ try{ R7D_CB=Java.registerClass({ name:"com.svy.LfLoadCb", superClass:Java.use("r7.d"), methods:{ onAdLoaded:function(x){}, onAdFailedToLoad:function(e){} } }); }catch(e){ send({t:"E",m:"loadcb:"+(""+e).slice(0,90)}); } }

var adsInited = false;
setTimeout(function(){ Java.perform(function(){
  // Earn pieces: keepalive+codec carry an AdMob-direct/Facebook video to completion headless;
  // navBlock stops an install-ad from backgrounding the app pre-reward.
  //  - installKeepAlive: bypass AdActivity/WebView/MediaPlayer onPause/onStop + hasWindowFocus.
  //  - installCodecSafety: hide HEVC/Dolby + redirect HW codec -> software AVC (HEVC stalls on LD).
  //  - installNavBlock: drop Play/market: intents so an install-ad can't background the app.
  installIdentity(); installKeepAlive(); installCodecSafety(); installNavBlock(); installFbForce(); makeListener(); makeFscc();
  send({t:"READY"});
});},400);

recv("identity", function onId(m){
  ID.android_id=m.android_id||"";
  ID.gaid=m.gaid||"";
  ID.app_set_id=m.app_set_id||"";
  SSV_UID=m.ssv_uid||"";
  UAGENT=m.uagent||"";
  var seedBase=ID.android_id||ID.gaid||SSV_UID||"onyx";
  ID.s_device_id=m.s_device_id||_detUuid(seedBase+"|mat2");
  ID.installation_id=m.installation_id||_detUuid(seedBase+"|sconfig");
  ID.photon_device_id=m.photon_device_id||_detUuid(seedBase+"|photon");
  ID.push_device_id=m.push_device_id||((ID.android_id||"0123456789abcdef")+_detUuid(seedBase+"|push").replace(/-/g,"")).slice(0,40);
  var mb=_parseUaModelBrand(UAGENT);
  ID.model=m.model||mb.model||"";
  ID.brand=m.brand||mb.brand||"";
  if(ID.model || ID.brand){
    Java.perform(function(){
      try{
        var B=Java.use("android.os.Build");
        if(ID.model){ B.MODEL.value=ID.model; B.DEVICE.value=ID.model; B.PRODUCT.value=ID.model; }
        if(ID.brand){ B.BRAND.value=ID.brand; B.MANUFACTURER.value=ID.brand; }
      }catch(e){}
    });
  }
  if(m.ad_unit) AD_UNIT=m.ad_unit;
  send({t:"IDENTITY_SET", ssv_uid:SSV_UID, s_device_id:ID.s_device_id, ua:UAGENT.length});
  recv("identity",onId);
});

// Earn strategy by network: AdMob-direct AND Facebook rewarded both complete + earn headless once
// SHOWN (installKeepAlive/installCodecSafety carry the video to the end), so both are shown. A
// Facebook "Ad 1 of 2" creative instead stalls on a forward button nothing advances headless;
// forceFbComplete calls the adapter's onRewardedVideoCompleted() to drive the reward directly, with
// fbStallWatchdog as the fallback net (reload a fresh ad if still unearned). Mintegral crashes the
// ARM-translated app headless, so a Mintegral/other mediated fill is DISCARDED + reloaded (capped).
var RELOAD_CAP = 6;
function _isAdMobDirect(adapter){ return (!adapter) || /admob/i.test(adapter); }
function _isFacebook(adapter){ return /facebook/i.test(""+adapter); }

// FB "Ad 1 of 2" stall recovery. A single Facebook rewarded video earns in ~15-30s once shown and
// an AdMob-direct fill in ~35s. A multi-ad "Ad 1 of 2" creative instead plays video 1 then waits on
// an on-screen forward button; headless nothing advances it, so it never rewards. forceFbComplete
// drives the reward via the adapter function first; this watchdog is the FALLBACK net if that fails:
// if a Facebook fill is still unearned after a generous grace
// window, treat it as a stalled multi-ad, finish its Activity, and load a fresh ad in the SAME watch
// (same seq). Python ignores the interim DISMISSED and keeps waiting (earn_timeout) for the retry's
// EARNED. Capped so a run of multi-ads can't loop past Python's earn budget.
function fbStallWatchdog(sq){
  setTimeout(function(){
    if(pend.earned || pend.seq!==sq || pend.phase!=="showing") return;
    if(pend.stallRetries===undefined) pend.stallRetries=0;
    if(pend.stallRetries>=2){ send({t:"FB_STALL_GIVEUP", seq:sq, n:pend.stallRetries}); return; }
    pend.stallRetries++;
    send({t:"FB_STALL_RETRY", seq:sq, n:pend.stallRetries});
    finishAdActivities();
    setTimeout(function(){ Java.perform(function(){ try{
      pend.phase="loading"; pend.rid=""; pend.adapter=""; pend.failed=0;
      _loadAttempt(sq, 0);
    }catch(e){ send({t:"FB_STALL_ERR", seq:sq, e:(""+e).slice(0,80)}); } }); }, 2000);
  }, 32000);
}
// FB "Ad 1 of 2": video 1 plays, a surface-drawn forward button appears, and the reward fires only
// after BOTH videos. Headless nobody advances it -> it stalls. We advance by CALLING A FUNCTION (not
// tapping): the obfuscated FB mediation adapter `u5.c` implements RewardedVideoAdListener and its
// onRewardedVideoCompleted() body is `f75296d.onVideoComplete(); f75296d.onUserEarnedReward();`
// (f75296d = the GMS MediationRewardedAdCallback), with NO sequence/counter guard — so one call
// drives the AdMob reward directly, bypassing video 2 AND the button. We capture the live adapter by
// hooking its onAdLoaded (where f75296d is set via the success callback). (Found by RE of the SDK.)
var FB_ADAPTER = null;
function installFbForce(){
  try{
    var C=Java.use("u5.c");
    if(C.onAdLoaded){
      C.onAdLoaded.overloads.forEach(function(ov){ ov.implementation=function(){
        try{ FB_ADAPTER=Java.retain(this); if(once("fbcap")) send({t:"FB_ADAPTER_CAP"}); }catch(e){}
        return ov.apply(this, arguments);
      }; });
    }
    send({t:"FB_FORCE_HOOKED"});
  }catch(e){ send({t:"E", m:"fbforce:"+(""+e).slice(0,90)}); }
}
// Resolve the live u5.c adapter: the one captured at onAdLoaded, else Java.choose the active one.
function _fbAdapter(){
  if(FB_ADAPTER) return FB_ADAPTER;
  var found=null;
  try{ Java.choose("u5.c",{ onMatch:function(inst){ if(!found) found=inst; }, onComplete:function(){} }); }catch(e){}
  return found;
}
// On a Facebook stall (unearned ~38s after show; a single FB ad earns <=30s), force the reward via
// the adapter FUNCTION. Fires BEFORE the reload watchdog (60s): a successful force earns and the
// watchdog never triggers; if the force fails (no adapter ref / throws), the watchdog reloads.
function forceFbComplete(sq){
  setTimeout(function(){
    if(pend.earned || pend.seq!==sq || pend.phase!=="showing") return;
    Java.scheduleOnMainThread(function(){ try{
      var a=_fbAdapter();
      if(a){ a.onRewardedVideoCompleted(); send({t:"FB_FORCE", seq:sq}); }
      else { send({t:"FB_FORCE_NOREF", seq:sq}); }
    }catch(e){ send({t:"FB_FORCE_ERR", seq:sq, e:(""+e).slice(0,100)}); } });
  }, 26000);
}
function doLoad(seq){ Java.perform(function(){ _loadAttempt(seq, 0); }); }
function _loadAttempt(seq, reloadN){
  try{
    var c=appCtx();
    var Z, i3c, j3c;
    try{ Z=Java.use("com.google.android.gms.internal.ads.zzcdj"); i3c=Java.use("c7.i3"); j3c=Java.use("c7.j3"); }
    catch(e){ send({t:"WATCH_ERR",seq:seq,e:"sdk not loaded: "+(""+e).slice(0,60)}); return; }
    ensureZzcdnHook(); if(!R7D_CB) makeLoadCb();
    pend.failed=0;
    var j3=j3c.$new(i3c.$new());
    var ad=Z.$new(c, AD_UNIT);
    var adRef=Java.retain(ad);
    ad.zza(j3, R7D_CB.$new());
    send(reloadN===0 ? {t:"WATCH_STARTED", seq:seq} : {t:"RELOAD", seq:seq, n:reloadN});
    var n=0; var iv=setInterval(function(){ n++; Java.perform(function(){
      if(pend.phase!=="loading"){ clearInterval(iv); return; }
      if(pend.failed){ clearInterval(iv); pend.phase="idle"; send({t:"LOAD_FAILED", seq:pend.seq, code:pend.failed}); return; }
      var info; try{ info=readInfo(adRef); }catch(e){ info={rid:"",adapter:""}; }
      if(info.rid){ clearInterval(iv);
        var adapter=info.adapter||""; var isFb=_isFacebook(adapter);
        if(!_isAdMobDirect(adapter) && !isFb){
          // Mintegral/other mediated: crashes/stalls headless -> discard + reload for a usable fill.
          send({t:"SKIP_MEDIATED", seq:pend.seq, adapter:adapter, n:reloadN});
          if(reloadN < RELOAD_CAP){ _loadAttempt(seq, reloadN+1); return; }
          pend.phase="idle"; send({t:"LOAD_NOADMOB", seq:pend.seq, adapter:adapter}); return;
        }
        pend.rid=info.rid; pend.adapter=adapter; pend.phase="showing";
        send({t:"LOADED", seq:pend.seq, rid:info.rid, adapter:adapter});
        var sq=pend.seq; var rid2=info.rid;
        // SSV first, then DELAY show() ~1200ms (proven in MIRAIMIND_ADMOB_RUNNER.md): a mediated
        // network (Mintegral/Facebook) needs 300-800ms to attach its SurfaceView + buffer the video;
        // calling show() too early throws "Code 3900: can't show because load is failed" ->
        // onAdFailedToShowFullScreenContent -> the ad is torn down = "shown but not earned".
        Java.scheduleOnMainThread(function(){ try{
          var ssv=buildSSV(rid2); if(ssv!==null){ adRef.setServerSideVerificationOptions(ssv); send({t:"SSV_SET", seq:sq, uid:SSV_UID}); }
          try{ var _fscc=makeFscc(); if(_fscc){ adRef.setFullScreenContentCallback(_fscc.$new()); send({t:"FSCC_SET",seq:sq}); } }catch(e){ send({t:"E",m:"setfscc:"+(""+e).slice(0,80)}); }
        }catch(e){ send({t:"E",m:"setssv:"+(""+e).slice(0,80)}); } });
        setTimeout(function(){ Java.scheduleOnMainThread(function(){ try{
          var act=currentActivity(); if(act===null){ send({t:"SHOW_ERR",seq:sq,e:"no activity"}); return; }
          adRef.show(act, MyListener.$new()); send({t:"SHOWN",seq:sq});
          if(isFb){ forceFbComplete(sq); fbStallWatchdog(sq); }   // Ad 1 of 2: force reward via adapter fn, else reload
        }catch(e){ send({t:"SHOW_ERR",seq:sq,e:(""+e).slice(0,120)}); } }); }, 1800);
        return;
      }
      if(n>60){ clearInterval(iv); pend.phase="idle"; send({t:"LOAD_TIMEOUT", seq:pend.seq}); }
    }); }, 400);
  }catch(e){ send({t:"WATCH_ERR", seq:seq, e:(""+e).slice(0,140)}); }
}

recv("watch", function onW(m){ send({t:"WATCH_RX", seq:(m&&m.seq)||0}); Java.perform(function(){
  try{
    seen={}; pend={ seq:(m&&m.seq)||0, phase:"loading", rid:"", adapter:"", earned:false, failed:0 };
    var c=appCtx();
    if(c===null){ send({t:"WATCH_ERR",seq:pend.seq,e:"no app context"}); return; }
    if(!adsInited){
      try{ Java.use("com.google.android.gms.ads.MobileAds").a(c); adsInited=true; send({t:"MOBILEADS_INIT"}); }catch(e){ send({t:"E",m:"init:"+(""+e).slice(0,70)}); }
      var sq=pend.seq; setTimeout(function(){ doLoad(sq); }, 2500);   // let init settle on first watch
    } else { doLoad(pend.seq); }
  }catch(e){ send({t:"WATCH_ERR",seq:(m&&m.seq)||0,e:(""+e).slice(0,120)}); }
}); recv("watch",onW); });

recv("dismiss", function onD(m){ Java.perform(function(){ finishAdActivities(); pend.phase="idle"; send({t:"DISMISSED"}); }); recv("dismiss",onD); });

// Liveness probe for the host: PONG is sent on the Frida JS thread, so a missing reply means the
// ARM-translated process froze on show and took the JS loop with it (hard-wedge) -> host reboots.
recv("ping", function onPing(m){ try{ send({t:"PONG", id:(m&&m.id)||0}); }catch(e){} recv("ping", onPing); });
setInterval(function(){},1000);
