// core/android/hooks/admob_ads.js
// Infrastructure: Android Hook for Google AdMob & Multi-Process Ad Runners
// Features:
// 1. Spoof Device IDs (AndroidID, GAID IPC) uniquely and stably per spawned slot process.
// 2. Bypass Pause/Freeze (Keep-Alive) for AdOverlay (zzm), MediaPlayer, and WebView.
// 3. Allows concurrent ad watching across multiple slot processes on a single Android instance.

import Java from "frida-java-bridge";

function runWhenJavaReady(callback) {
    function tryHook() {
        try {
            Java.perform(function () {
                try {
                    callback();
                } catch (e) {
                    console.log("   [-] Error inside Java.perform callback: " + e);
                }
            });
        } catch (err) {
            console.log("   [-] Java.perform error: " + err);
        }
    }

    if (typeof Java !== "undefined" && Java.available) {
        tryHook();
        return;
    }

    var attempts = 0;
    var maxAttempts = 250; // 5 seconds (250 * 20ms)
    var timer = setInterval(function () {
        attempts++;
        if (typeof Java !== "undefined" && Java.available) {
            clearInterval(timer);
            tryHook();
        } else if (attempts >= maxAttempts) {
            clearInterval(timer);
            console.log("   [-] Java runtime not available after 5s timeout, skipping Java hooks.");
        }
    }, 20);
}

runWhenJavaReady(function () {
    console.log("[*] ===================================================");
    console.log("[*] [ADMOB_HOOK] Initializing AdMob Keep-Alive and ID Spoofing...");
    console.log("[*] ===================================================");

    var Application = Java.use("android.app.Application");

    function getProcessNameSafe() {
        try {
            return Application.getProcessName() || "slot_default";
        } catch (e) {
            return "slot_default";
        }
    }

    function randHex(len) {
        var chars = "0123456789abcdef";
        var out = "";
        for (var i = 0; i < len; i++) {
            out += chars.charAt(Math.floor(Math.random() * chars.length));
        }
        return out;
    }

    // Process-level memoized IDs: generated once per slot process spawn to bypass
    // Google AdMob's 60-second per-GAID/AppSetId frequency cap ([CODE:3] Frequency cap reached),
    // while remaining 100% consistent across Ad Load, Show, and SSV callbacks within the process.
    var sCachedAndroidId = null;
    var sCachedGaid = null;

    // -------------------------------------------------------------
    // 1. SPOOF ANDROID_ID PER PROCESS (MEMOIZED, JNI-SAFE)
    // -------------------------------------------------------------
    try {
        var SettingsSecure = Java.use("android.provider.Settings$Secure");
        SettingsSecure.getString.overload("android.content.ContentResolver", "java.lang.String").implementation = function (resolver, name) {
            if (name !== null && name.toString() === "android_id") {
                if (sCachedAndroidId === null) {
                    var proc = getProcessNameSafe();
                    sCachedAndroidId = "feed" + randHex(12);
                    console.log("   [SPOOF ANDROID_ID] Process: " + proc + " => Stable fake android_id=" + sCachedAndroidId);
                }
                return sCachedAndroidId;
            }
            return this.getString(resolver, name);
        };
        console.log("   [Layer 1] Settings.Secure.getString hooked (Memoized per process, JNI-safe).");
    } catch (e) {
        console.log("   [-] Error hooking Settings.Secure: " + e);
    }

    // -------------------------------------------------------------
    // 2. SPOOF GOOGLE ADVERTISING ID (GAID) VIA BINDER IPC (MEMOIZED)
    // -------------------------------------------------------------
    try {
        var BinderProxy = Java.use("android.os.BinderProxy");
        BinderProxy.transact.implementation = function (code, data, reply, flags) {
            var desc = null;
            try {
                desc = this.getInterfaceDescriptor();
            } catch (e) {}

            if (desc && desc.indexOf("AdvertisingId") !== -1) {
                if (sCachedGaid === null) {
                    sCachedGaid = (
                        randHex(8) + "-" +
                        randHex(4) + "-4" +
                        randHex(3) + "-a" +
                        randHex(3) + "-" +
                        randHex(12)
                    );
                    var proc = getProcessNameSafe();
                    console.log("   [SPOOF GAID] Process: " + proc + " => Stable fake GAID: " + sCachedGaid);
                }

                if (code === 1 && reply) {
                    // getId() -> 0 (no exception) + gaid string
                    try {
                        reply.setDataPosition(0);
                        reply.writeInt(0);
                        reply.writeString(sCachedGaid);
                        reply.setDataPosition(0);
                        return true;
                    } catch (e1) {}
                } else if (code === 2 && reply) {
                    // isLimitAdTrackingEnabled() -> 0 (no exception) + 0 (false)
                    try {
                        reply.setDataPosition(0);
                        reply.writeInt(0);
                        reply.writeInt(0);
                        reply.setDataPosition(0);
                        return true;
                    } catch (e2) {}
                }
                return this.transact(code, data, reply, flags);
            }

            return this.transact(code, data, reply, flags);
        };
        console.log("   [Layer 2] BinderProxy.transact hooked (Memoized GAID per process, SIGSEGV-safe).");
    } catch (e) {
        console.log("   [-] Error hooking BinderProxy: " + e);
    }

    // -------------------------------------------------------------
    // 3. BYPASS VIEW & ACTIVITY FOCUS (NON-RECURSIVE)
    // -------------------------------------------------------------
    try {
        var View = Java.use("android.view.View");
        View.hasWindowFocus.implementation = function () {
            return true;
        };
        View.isShown.implementation = function () {
            return true;
        };
        View.getWindowVisibility.implementation = function () {
            return 0; // View.VISIBLE
        };
        console.log("   [Layer 3] View focus & visibility overridden (hasWindowFocus=true, isShown=true, getWindowVisibility=0).");
    } catch (e) {
        console.log("   [-] Error hooking View: " + e);
    }

    try {
        var Activity = Java.use("android.app.Activity");
        Activity.hasWindowFocus.implementation = function () {
            return true;
        };
        var orig_finishAndRemoveTask = Activity.finishAndRemoveTask.overload();
        orig_finishAndRemoveTask.implementation = function () {
            var clsName = "";
            try {
                clsName = "" + this.getClass().getName();
            } catch (e) {}
            if (clsName.indexOf("Slot") !== -1 || clsName.indexOf("DebugActivity") !== -1) {
                console.log("   [KEEP-ALIVE] Blocked premature finishAndRemoveTask() on " + clsName + " to preserve process for SSV webhook!");
                return;
            }
            return orig_finishAndRemoveTask.call(this);
        };
        var orig_finish = Activity.finish.overload();
        orig_finish.implementation = function () {
            var clsName = "";
            try {
                clsName = "" + this.getClass().getName();
            } catch (e) {}
            if (clsName.indexOf("Slot") !== -1 || clsName.indexOf("DebugActivity") !== -1) {
                console.log("   [KEEP-ALIVE] Blocked premature finish() on " + clsName + " to preserve process for SSV webhook!");
                return;
            }
            return orig_finish.call(this);
        };
        console.log("   [Layer 4] Activity.hasWindowFocus & SSV Keep-Alive (finishAndRemoveTask/finish guard) active.");
    } catch (e) {
        console.log("   [-] Error hooking Activity: " + e);
    }

    // -------------------------------------------------------------
    // 5. GOOGLE ADMOB ADOVERLAY CONTROLLER (zzm) KEEP-ALIVE
    // -------------------------------------------------------------
    try {
        var zzm = Java.use("com.google.android.gms.ads.internal.overlay.zzm");
        zzm.zzo.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked zzm.zzo (AdOverlay onPause) -> Background ad playback continues!");
        };
        zzm.zzu.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked zzm.zzu (AdOverlay onStop) -> Background ad playback continues!");
        };
        zzm.zzv.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked zzm.zzv (AdOverlay onUserLeaveHint)!");
        };
        console.log("   [Layer 5] Google AdOverlay (zzm) keep-alive active (zzo, zzu, zzv bypassed).");
    } catch (e) {
        console.log("   [-] Note: zzm class not loaded or differently named: " + e);
    }

    try {
        var Activity = Java.use("android.app.Activity");
        var AdActivity = Java.use("com.google.android.gms.ads.AdActivity");
        AdActivity.onPause.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked AdActivity.onPause() -> Google ad keeps playing in background!");
            Activity.onPause.call(this);
        };
        AdActivity.onStop.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked AdActivity.onStop() -> Google ad keeps playing in background!");
            Activity.onStop.call(this);
        };
        console.log("   [Layer 5b] Hooked AdActivity (onPause & onStop bypassed).");
    } catch (e) {
        console.log("   [-] Note: AdActivity hook: " + e);
    }

    try {
        var Activity = Java.use("android.app.Activity");
        var AudienceNetworkActivity = Java.use("com.facebook.ads.AudienceNetworkActivity");
        AudienceNetworkActivity.onPause.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked AudienceNetworkActivity.onPause() -> FB ad keeps playing in background!");
            Activity.onPause.call(this);
        };
        AudienceNetworkActivity.onStop.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked AudienceNetworkActivity.onStop() -> FB ad keeps playing in background!");
            Activity.onStop.call(this);
        };
        console.log("   [Layer 5c] Hooked AudienceNetworkActivity (onPause & onStop bypassed).");
    } catch (e) {
        console.log("   [-] Note: AudienceNetworkActivity hook: " + e);
    }

    // -------------------------------------------------------------
    // 6. PREVENT WebView.onPause & pauseTimers FOR ADMOB
    // -------------------------------------------------------------
    try {
        var WebView = Java.use("android.webkit.WebView");
        WebView.onPause.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked WebView.onPause() -> WebView remains active!");
        };
        WebView.pauseTimers.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked WebView.pauseTimers() -> WebView timers running!");
        };
        console.log("   [Layer 6] Blocked WebView.onPause() and pauseTimers().");
    } catch (e) {
        console.log("   [-] Error hooking WebView: " + e);
    }

    // -------------------------------------------------------------
    // 7. PREVENT MediaPlayer PAUSE IN BACKGROUND
    // -------------------------------------------------------------
    try {
        var MediaPlayer = Java.use("android.media.MediaPlayer");
        MediaPlayer.pause.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Intercepted MediaPlayer.pause() -> Kept alive in background!");
        };
        console.log("   [Layer 7] MediaPlayer.pause() keep-alive active.");
    } catch (e) {
        console.log("   [-] Error hooking MediaPlayer: " + e);
    }

    // -------------------------------------------------------------
    // 8. DIAGNOSTIC HOOK FOR ADAPTER CALLS & EXCEPTIONS
    // -------------------------------------------------------------
    try {
        var zzewp = Java.use("com.google.android.gms.internal.ads.zzewp");
        zzewp.apply.overload("java.lang.Object").implementation = function (obj) {
            if (obj !== null) {
                try {
                    var Log = Java.use("android.util.Log");
                    var Throwable = Java.use("java.lang.Throwable");
                    var ex = Java.cast(obj, Throwable);
                    console.log("   [ADAPTER EXCEPTION] " + Log.getStackTraceString(ex));
                } catch (err) {}
            }
            return this.apply(obj);
        };
        console.log("   [Layer 8] Mediation Adapter exception diagnostic hook active.");
    } catch (e) {
        console.log("   [-] Note: zzewp class not available for diagnostic hook: " + e);
    }

    // -------------------------------------------------------------
    // 9. ADAPTER VERSIONINFO HOOK (SAFE ERROR BOUNDARY)
    // -------------------------------------------------------------
    try {
        var zzbve = Java.use("com.google.android.gms.internal.ads.zzbve");
        var zzbvg = Java.use("com.google.android.gms.internal.ads.zzbvg");
        var orig_zzf = zzbve.zzf;
        var orig_zzg = zzbve.zzg;
        zzbve.zzf.implementation = function () {
            try {
                return orig_zzf.call(this);
            } catch (err) {
                console.log("   [HOOK] zzbve.zzf fallback -> zzbvg(16, 5, 0)");
                return zzbvg.$new(16, 5, 0);
            }
        };
        zzbve.zzg.implementation = function () {
            try {
                return orig_zzg.call(this);
            } catch (err) {
                console.log("   [HOOK] zzbve.zzg fallback -> zzbvg(16, 5, 0)");
                return zzbvg.$new(16, 5, 0);
            }
        };
        console.log("   [Layer 9] Hooked zzbve.zzf & zzg (VersionInfo safe error boundary).");
    } catch (e) {
        console.log("   [-] Note: zzbve not found: " + e);
    }

    // -------------------------------------------------------------
    // 10. ADAPTER COLLECT SIGNALS SAFE ERROR BOUNDARY
    // -------------------------------------------------------------
    try {
        var zzbve2 = Java.use("com.google.android.gms.internal.ads.zzbve");
        var orig_zzh = zzbve2.zzh;
        zzbve2.zzh.implementation = function (context, signalConfig, serverParams, mediationExtras, adSize, callback) {
            console.log("   [HOOK] zzbve.zzh (collectSignals) executing for adapter config: " + signalConfig);
            try {
                return orig_zzh.call(this, context, signalConfig, serverParams, mediationExtras, adSize, callback);
            } catch (err) {
                console.log("   [HOOK] zzbve.zzh adapter error: " + err + " -> Safely signaling success with empty token.");
                if (callback) {
                    try {
                        callback.zze("");
                    } catch (cbErr) {
                        console.log("   [HOOK] Callback error: " + cbErr);
                    }
                }
            }
        };
        console.log("   [Layer 10] Hooked zzbve.zzh (collectSignals safe error boundary).");
    } catch (e) {
        console.log("   [-] Note: zzbve.zzh hook error: " + e);
    }

    // -------------------------------------------------------------
    // 11. MEDIACODEC SAFE EMULATOR SOFTWARE DECODER FALLBACK
    // -------------------------------------------------------------
    try {
        var MediaCodec = Java.use("android.media.MediaCodec");
        var IOException = Java.use("java.io.IOException");
        var orig_createByCodecName = MediaCodec.createByCodecName;
        MediaCodec.createByCodecName.implementation = function (name) {
            if (name && (name.indexOf("c2.android") !== -1 || name.indexOf("google") !== -1)) {
                return orig_createByCodecName.call(this, name);
            }
            if (name && (name.indexOf("avc") !== -1 || name.indexOf("h264") !== -1)) {
                console.log("   [HOOK] MediaCodec.createByCodecName(" + name + ") -> Safe redirect to OMX.google.h264.decoder");
                try {
                    return orig_createByCodecName.call(this, "OMX.google.h264.decoder");
                } catch (e) {}
            }
            if (name && (name.indexOf("hevc") !== -1 || name.indexOf("h265") !== -1)) {
                console.log("   [HOOK] MediaCodec.createByCodecName(" + name + ") -> Safe redirect to OMX.google.hevc.decoder");
                try {
                    return orig_createByCodecName.call(this, "OMX.google.hevc.decoder");
                } catch (e) {}
            }
            try {
                return orig_createByCodecName.call(this, name);
            } catch (err) {
                console.log("   [HOOK] MediaCodec.createByCodecName(" + name + ") failed: " + err);
                throw IOException.$new("Hardware codec disabled on emulator");
            }
        };
        var orig_createDecoderByType = MediaCodec.createDecoderByType;
        MediaCodec.createDecoderByType.implementation = function (type) {
            if (type && (type.indexOf("avc") !== -1 || type.indexOf("h264") !== -1)) {
                try {
                    return orig_createByCodecName.call(this, "OMX.google.h264.decoder");
                } catch (e) {}
            }
            if (type && (type.indexOf("hevc") !== -1 || type.indexOf("h265") !== -1)) {
                try {
                    return orig_createByCodecName.call(this, "OMX.google.hevc.decoder");
                } catch (e) {}
            }
            return orig_createDecoderByType.call(this, type);
        };
        console.log("   [Layer 11] MediaCodec hooked (Safe emulator software decoder redirect).");
    } catch (e) {
        console.log("   [-] Note: MediaCodec hook error: " + e);
    }

    // -------------------------------------------------------------
    // 12. MEDIATION AUTO-REWARD & AUTO-DISMISS CONTROLLER
    // -------------------------------------------------------------
    try {
        var MintegralRewardedAd = Java.use("com.google.ads.mediation.mintegral.mediation.MintegralRewardedAd");
        var RewardInfo = Java.use("com.mbridge.msdk.out.RewardInfo");
        var completedMintegralMap = {};
        var videoCompletedMap = {};
        var onAdCloseDispatchedMap = {};

        var orig_onAdClose = MintegralRewardedAd.onAdClose;
        MintegralRewardedAd.onAdClose.implementation = function (ids, rewardInfo) {
            var key = "" + this.hashCode();
            if (onAdCloseDispatchedMap[key]) {
                console.log("   [MINTEGRAL] Suppressing duplicate onAdClose (key=" + key + ")");
                return;
            }
            onAdCloseDispatchedMap[key] = true;
            var finalRewardInfo = rewardInfo;
            try {
                if (!finalRewardInfo || !finalRewardInfo.isCompleteView()) {
                    finalRewardInfo = RewardInfo.$new(true, 0);
                }
            } catch (e) {}
            console.log("   [MINTEGRAL] Dispatching single onAdClose(isCompleteView=true, key=" + key + ") to AdMob!");
            return orig_onAdClose.call(this, ids, finalRewardInfo);
        };

        function completeMintegral(instance, ids, key, trigger) {
            if (completedMintegralMap[key]) {
                return;
            }
            completedMintegralMap[key] = true;
            console.log("   [MINTEGRAL] Triggering complete view via " + trigger + " (key=" + key + ")");

            var matchedActivity = false;
            try {
                Java.choose("com.mbridge.msdk.reward.player.MBRewardVideoActivity", {
                    onMatch: function (act) {
                        try {
                            if (!act.isFinishing()) {
                                matchedActivity = true;
                                console.log("   [MINTEGRAL] Auto-finishing MBRewardVideoActivity via Java.choose!");
                                act.finish();
                            }
                        } catch (e) {}
                    },
                    onComplete: function () {}
                });
            } catch (e) {}

            var selfRef = Java.retain(instance);
            var idsRef = Java.retain(ids);
            setTimeout(function () {
                Java.perform(function () {
                    if (!onAdCloseDispatchedMap[key]) {
                        try {
                            console.log("   [MINTEGRAL] Fallback onAdClose dispatch (matchedActivity=" + matchedActivity + ")");
                            var rewardInfo = RewardInfo.$new(true, 0);
                            selfRef.onAdClose(idsRef, rewardInfo);
                        } catch (err) {
                            console.log("   [MINTEGRAL] Error in fallback onAdClose: " + err);
                        }
                    }
                });
            }, 1500);
        }

        var orig_onVideoComplete = MintegralRewardedAd.onVideoComplete;
        MintegralRewardedAd.onVideoComplete.implementation = function (ids) {
            var key = "" + this.hashCode();
            videoCompletedMap[key] = true;
            console.log("   [MINTEGRAL] onVideoComplete received (key=" + key + ")!");
            orig_onVideoComplete.call(this, ids);
            var selfRef = Java.retain(this);
            var idsRef = Java.retain(ids);
            setTimeout(function () {
                Java.perform(function () {
                    completeMintegral(selfRef, idsRef, key, "onVideoComplete");
                });
            }, 1500);
        };

        var orig_onEndcardShow = MintegralRewardedAd.onEndcardShow;
        MintegralRewardedAd.onEndcardShow.implementation = function (ids) {
            var key = "" + this.hashCode();
            console.log("   [MINTEGRAL] onEndcardShow received (key=" + key + ", videoCompleted=" + !!videoCompletedMap[key] + ")!");
            orig_onEndcardShow.call(this, ids);
            if (videoCompletedMap[key] || completedMintegralMap[key]) {
                return;
            }
            var selfRef = Java.retain(this);
            var idsRef = Java.retain(ids);
            // Playable / interactive endcard-only ads show endcard at T=1s and run a 15s countdown.
            // Wait 18s before auto-closing so Mintegral SDK finishes its countdown and SSV callback.
            setTimeout(function () {
                Java.perform(function () {
                    completeMintegral(selfRef, idsRef, key, "onEndcardShow_playable_18s");
                });
            }, 18000);
        };

        console.log("   [Layer 12a] Mintegral auto-reward & auto-dismiss hook active.");
    } catch (e) {
        console.log("   [-] Note: MintegralRewardedAd hook: " + e);
    }

    try {
        var MBBidRewardVideoHandler = Java.use("com.mbridge.msdk.out.MBBidRewardVideoHandler");
        if (MBBidRewardVideoHandler.isBidReady) {
            MBBidRewardVideoHandler.isBidReady.implementation = function () {
                var ready = this.isBidReady();
                console.log("   [MINTEGRAL] MBBidRewardVideoHandler.isBidReady() -> " + ready);
                return ready;
            };
        }
        if (MBBidRewardVideoHandler.isReady) {
            MBBidRewardVideoHandler.isReady.implementation = function () {
                var ready = this.isReady();
                console.log("   [MINTEGRAL] MBBidRewardVideoHandler.isReady() -> " + ready);
                return ready;
            };
        }
        console.log("   [Layer 12c] Mintegral MBBidRewardVideoHandler.isBidReady/isReady hooked.");
    } catch (e) {
        console.log("   [-] Note: MBBidRewardVideoHandler hook: " + e);
    }

    try {
        var MBRewardVideoHandler = Java.use("com.mbridge.msdk.out.MBRewardVideoHandler");
        MBRewardVideoHandler.isReady.overload().implementation = function () {
            var ready = this.isReady();
            console.log("   [MINTEGRAL] MBRewardVideoHandler.isReady() -> " + ready);
            return ready;
        };
        console.log("   [Layer 12d] Mintegral MBRewardVideoHandler.isReady hooked.");
    } catch (e) {
        console.log("   [-] Note: MBRewardVideoHandler hook: " + e);
    }

    // -------------------------------------------------------------
    // 12e. MINTEGRAL MBRewardVideoActivity KEEP-ALIVE
    // -------------------------------------------------------------
    try {
        var Activity = Java.use("android.app.Activity");
        var MBRewardVideoActivity = Java.use("com.mbridge.msdk.reward.player.MBRewardVideoActivity");
        MBRewardVideoActivity.onPause.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked MBRewardVideoActivity.onPause() -> Mintegral video playback continues!");
            Activity.onPause.call(this);
        };
        MBRewardVideoActivity.onStop.implementation = function () {
            console.log("   [BYPASS KEEP-ALIVE] Blocked MBRewardVideoActivity.onStop() -> Mintegral video playback continues!");
            Activity.onStop.call(this);
        };
        console.log("   [Layer 12e] Hooked MBRewardVideoActivity (onPause & onStop bypassed).");
    } catch (e) {
        console.log("   [-] Note: MBRewardVideoActivity hook: " + e);
    }

    try {
        var FacebookRewardedAd = Java.use("com.google.ads.mediation.facebook.FacebookRewardedAd");
        var orig_onFbVideoComplete = FacebookRewardedAd.onRewardedVideoCompleted;
        FacebookRewardedAd.onRewardedVideoCompleted.implementation = function () {
            console.log("   [FACEBOOK] onRewardedVideoCompleted received!");
            orig_onFbVideoComplete.call(this);

            setTimeout(function () {
                Java.perform(function () {
                    try {
                        Java.choose("com.facebook.ads.AudienceNetworkActivity", {
                            onMatch: function (act) {
                                try {
                                    if (!act.isFinishing()) {
                                        console.log("   [FACEBOOK] Auto-finishing AudienceNetworkActivity via Java.choose!");
                                        act.finish();
                                    }
                                } catch (e) {}
                            },
                            onComplete: function () {}
                        });
                    } catch (e) {}
                });
            }, 1200);
        };
        console.log("   [Layer 12b] Facebook auto-reward & auto-dismiss hook active.");
    } catch (e) {
        console.log("   [-] Note: FacebookRewardedAd hook: " + e);
    }

    console.log("[READY] All multi-process hooks active!");
});

