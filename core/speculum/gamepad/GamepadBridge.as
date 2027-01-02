package speculum.gamepad
{
    import flash.display.Sprite;
    import flash.display.Stage;
    import flash.events.Event;
    import flash.events.GameInputEvent;
    import flash.events.MouseEvent;
    import flash.events.TimerEvent;
    import flash.net.URLLoader;
    import flash.net.URLRequest;
    import flash.text.TextField;
    import flash.text.TextFormat;
    import flash.system.System;
    import flash.ui.GameInput;
    import flash.ui.GameInputControl;
    import flash.ui.GameInputDevice;
    import flash.utils.Timer;
    import flash.utils.getTimer;

    /**
     * Native ActionScript gamepad layer.
     *
     * Flash Player 32 exposes XInput controllers directly through
     * flash.ui.GameInput.  That removes the old Python -> TCP -> Flash socket
     * hop entirely: the injected Main.swf polls GameInput itself at ~120 Hz and
     * turns held buttons/sticks into synthetic KeyboardEvents on the shared
     * stage.  The injected game SWF reads those through its own keyboard
     * handlers (com.nitrome.game.Key on Double Edged).
     *
     * Control ids for an XInput pad (verified on Flash Player 32, 0.4.0):
     *   AXIS_0/1 left stick, AXIS_2/3 right stick
     *   BUTTON_4..7 A/B/X/Y, 8/9 LB/RB, 10/11 LT/RT
     *   12 Back, 13 Start, 14 L3, 15 R3
     *   16 D-pad up, 17 down, 18 left, 19 right
     */
    public class GamepadBridge extends Sprite
    {
        public static const VERSION:String = "0.3.0-native";

        private var config:GamepadConfig;
        private var injector:KeyInjector;
        private var actions:InputActions;
        private var keyProvider:IKeyProvider = null;
        private var keyProviderConfig:String = "";

        private var stageNow:Stage = null;
        private var gameInput:GameInput = null;
        private var device:GameInputDevice = null;
        private var controls:Object = {};

        private var tickTimer:Timer = null;
        private var status:String = "starting";
        private var _frameCount:int = 0;
        private var _injectedAtStart:int = 0;

        private var diag:TextField = null;
        private var diagHost:Sprite = null;
        private var diagMinimized:Boolean = false;
        private var lastDiagUpdate:Number = 0;
        private var _fps:Number = 0;
        private var _lastFpsAt:Number = 0;
        private var _lastFpsFrames:int = 0;
        private var copyBtn:TextField = null;
        private var foldBtn:TextField = null;
        private var _copyStatus:String = "";

        private var logTimer:Timer = null;
        private var logLoader:URLLoader = null;
        private var logQueue:Array = [];
        private var logText:String = "";
        private var logStatus:String = "memory";
        private var _errorTotal:int = 0;
        private var _errorUnique:int = 0;
        private var _errorMap:Object = {};
        private var _lastErrorShort:String = "";
        private var _lastHeldLogged:String = "";

        public function GamepadBridge()
        {
            config = new GamepadConfig();
            actions = new InputActions(config);
            actions.onKeyChange = onActionKeyChange;
            initGameInput();
            logLine("session start native=" + VERSION + " GameInputSupported="
                + GameInput.isSupported + " devices=" + GameInput.numDevices);
            loadConfig();
        }

        // -- lifecycle ------------------------------------------------------

        private function initGameInput():void
        {
            if (!GameInput.isSupported)
            {
                status = "GameInput not supported";
                trace("[gamepad] GameInput.isSupported=false");
                return;
            }
            gameInput = new GameInput();
            gameInput.addEventListener(GameInputEvent.DEVICE_ADDED, onDeviceAdded);
            gameInput.addEventListener(GameInputEvent.DEVICE_REMOVED, onDeviceRemoved);
            trace("[gamepad] native GameInput available, devices=" + GameInput.numDevices);
        }

        /**
         * Called by SpeculumLoader once the game SWF is on stage.
         * Starts the poll timer; the game's KeyboardEvent listeners are already
         * registered by this point (or will be during their first frame).
         */
        public function attach(stageRef:Stage, port:int = -1, host:String = null):void
        {
            disposing();
            stageNow = stageRef;
            injector = new KeyInjector(stageRef);
            applyConfig();
            scanDevices();
            tickTimer = new Timer(config.pollIntervalMs > 0 ? config.pollIntervalMs : 8);
            tickTimer.addEventListener(TimerEvent.TIMER, onTick);
            tickTimer.start();
            trace("[gamepad] native attach(): stage=" + stageRef
                + " timer=" + tickTimer.delay + "ms status=" + status);
            logLine("attach: timer=" + tickTimer.delay + "ms status=" + status);
        }

        private function disposing():void
        {
            flushLogQueue();
            destroyDiag();
            stageNow = null;
            if (tickTimer != null)
            {
                tickTimer.stop();
                tickTimer.removeEventListener(TimerEvent.TIMER, onTick);
                tickTimer = null;
            }
            if (logTimer != null)
            {
                logTimer.stop();
                logTimer.removeEventListener(TimerEvent.TIMER, onLogTimer);
                logTimer = null;
            }
            if (injector != null)
            {
                injector.releaseAll();
            }
        }

        private function onTick(event:TimerEvent):void
        {
            _frameCount++;
            try
            {
                if (injector == null)
                {
                    return;
                }
                if (device == null)
                {
                    if (!scanDevices())
                    {
                        injector.releaseAll();
                        if (config.diag) updateDiag();
                        return;
                    }
                }
                if (!device.enabled)
                {
                    try { device.enabled = true; } catch (error:Error) { }
                }
                pumpKeys();
                if (config.diag)
                {
                    updateDiag();
                }
            }
            catch (error:Error)
            {
                recordError("GamepadBridge.onTick: " + error.message, error.getStackTrace());
            }
        }

        // -- GameInput ------------------------------------------------------

        private function scanDevices():Boolean
        {
            if (!GameInput.isSupported || GameInput.numDevices <= 0)
            {
                status = "waiting for controller";
                return false;
            }
            for (var i:int = 0; i < GameInput.numDevices; i++)
            {
                var candidate:GameInputDevice = GameInput.getDeviceAt(i);
                if (candidate != null)
                {
                    selectDevice(candidate);
                    return true;
                }
            }
            return false;
        }

        private function selectDevice(candidate:GameInputDevice):void
        {
            if (device == candidate && candidate.enabled)
            {
                return;
            }
            device = candidate;
            if (!device.enabled)
            {
                try { device.enabled = true; } catch (error:Error) { }
            }
            controls = {};
            for (var i:int = 0; i < device.numControls; i++)
            {
                var control:GameInputControl = device.getControlAt(i);
                if (control != null)
                {
                    controls[control.id] = control;
                }
            }
            status = "ready: " + device.name;
            trace("[gamepad] native device selected: " + device.name
                + " id=" + device.id + " controls=" + device.numControls);
            logLine("device selected: " + device.name + " id=" + device.id
                + " controls=" + device.numControls);
        }

        private function onDeviceAdded(event:GameInputEvent):void
        {
            trace("[gamepad] DEVICE_ADDED " + event.device);
            logLine("DEVICE_ADDED " + event.device);
            if (device == null)
            {
                selectDevice(event.device as GameInputDevice);
            }
        }

        private function onDeviceRemoved(event:GameInputEvent):void
        {
            trace("[gamepad] DEVICE_REMOVED " + event.device);
            logLine("DEVICE_REMOVED " + event.device);
            if (event.device == device)
            {
                device = null;
                controls = {};
                status = "controller removed";
                if (injector != null) injector.releaseAll();
                scanDevices();
            }
        }

        private function button(id:String):Boolean
        {
            var control:GameInputControl = controls[id] as GameInputControl;
            return control != null && control.value > 0.5;
        }

        private function axis(id:String):Number
        {
            var control:GameInputControl = controls[id] as GameInputControl;
            return control == null ? 0 : Number(control.value);
        }

        // -- config ---------------------------------------------------------

        private function loadConfig():void
        {
            var loader:URLLoader = new URLLoader();
            loader.addEventListener(Event.COMPLETE, onConfigLoaded);
            loader.addEventListener(flash.events.IOErrorEvent.IO_ERROR, onConfigFailed);
            loader.addEventListener(flash.events.SecurityErrorEvent.SECURITY_ERROR, onConfigFailed);
            try
            {
                loader.load(new URLRequest("gamepad.json?t=" + getTimer()));
            }
            catch (error:Error)
            {
                onConfigFailed(null);
            }
        }

        private function onConfigLoaded(event:Event):void
        {
            try
            {
                config = GamepadConfig.parse(JSON.parse(event.target.data));
            }
            catch (error:Error)
            {
                trace("[gamepad] gamepad.json parse failed: " + error.message);
                return;
            }
            trace("[gamepad] gamepad.json loaded: diag=" + config.diag
                + " diagKeys=" + config.diagKeys
                + " provider=" + config.gameKeyProvider
                + " poll=" + config.pollIntervalMs + "ms");
            logLine("config: diag=" + config.diag + " diagKeys=" + config.diagKeys
                + " provider=" + config.gameKeyProvider
                + " poll=" + config.pollIntervalMs + "ms"
                + " logFile=" + config.logFile);
            applyConfig();
        }

        private function onConfigFailed(event:Event):void
        {
            trace("[gamepad] gamepad.json unavailable; using built-in fallback mapping");
        }

        private function applyConfig():void
        {
            if (actions == null)
            {
                actions = new InputActions(config);
            }
            else
            {
                actions.setConfig(config);
            }
            if (injector != null)
            {
                injector.setRepeat(config.repeatInitialDelayMs, config.repeatIntervalMs);
                injector.setMinHold(config.minKeyHoldMs);
            }
            actions.traceKeys = config.diagKeys || config.diag;
            configureKeyProvider();
            startLogTimer();
            if (config.diag)
            {
                if (diagHost == null && stageNow != null)
                {
                    buildDiag(stageNow);
                }
            }
            else if (diagHost != null)
            {
                destroyDiag();
            }
            trace("[gamepad] config applied: diag=" + config.diag
                + " traceKeys=" + actions.traceKeys
                + " provider=" + config.gameKeyProvider
                + " minHold=" + config.minKeyHoldMs + "ms");
            logLine("config applied: diag=" + config.diag
                + " traceKeys=" + actions.traceKeys
                + " provider=" + config.gameKeyProvider
                + " minHold=" + config.minKeyHoldMs + "ms");
        }

        private function onActionKeyChange(kind:String, code:int, action:String):void
        {
            logLine("key " + kind + " " + EKey.describe(code) + " (" + code
                + ") action=" + action);
        }

        private function configureKeyProvider():void
        {
            var providerName:String = config.gameKeyProvider == null
                ? ""
                : String(config.gameKeyProvider).toLowerCase();
            var identity:String = providerName + "|" + config.gameKeyClass
                + "|" + config.gameKeyPlayer;
            if (identity == keyProviderConfig)
            {
                return;
            }
            keyProviderConfig = identity;
            keyProvider = null;
            if (providerName == "nitrome")
            {
                keyProvider = new NitromeKeyProvider(
                    config.gameKeyClass, config.gameKeyPlayer
                );
            }
        }

        // -- input translation ---------------------------------------------

        private function pumpKeys():void
        {
            if (injector == null)
            {
                return;
            }
            if (keyProvider != null)
            {
                keyProvider.sync(config);
            }
            injector.flush();
            actions.dispatch(injector, directionState(), {
                attack: button("BUTTON_4"),
                skill1: button("BUTTON_5"),
                skill2: button("BUTTON_6"),
                skill3: button("BUTTON_7"),
                skill4: button("BUTTON_8"),
                skill5: button("BUTTON_9"),
                skill6: button("BUTTON_13"),
                start: button("BUTTON_12"),
                back: button("BUTTON_14"),
                swap: button("BUTTON_14"),
                pick: button("BUTTON_15")
            });
        }

        private function directionState():Object
        {
            var stick:Number = config.stickThreshold;
            if (stick > 1) stick = stick / 32768;
            var padStick:Number = config.padStickThreshold;
            if (padStick > 1) padStick = padStick / 32768;

            var lx:Number = axis("AXIS_0");
            var ly:Number = axis("AXIS_1");
            var left:Boolean = button("BUTTON_18") || lx < -stick;
            var right:Boolean = button("BUTTON_19") || lx > stick;
            var up:Boolean = button("BUTTON_16") || ly > stick;
            var down:Boolean = button("BUTTON_17") || ly < -stick;

            if (config.cardinalOnlyDiagonals)
            {
                var diagonal:Boolean = (left || right) && (up || down);
                if (diagonal && !button("BUTTON_16") && !button("BUTTON_17"))
                {
                    var strong:Boolean = Math.abs(lx) >= padStick || Math.abs(ly) >= padStick;
                    if (!strong)
                    {
                        if (Math.abs(lx) >= Math.abs(ly))
                        {
                            up = false;
                            down = false;
                        }
                        else
                        {
                            left = false;
                            right = false;
                        }
                    }
                }
            }
            return {left: left, right: right, up: up, down: down};
        }

        // -- logging and error collection -----------------------------------

        private function stamp():String
        {
            var d:Date = new Date();
            function p(n:int):String
            {
                return n < 10 ? "0" + n : String(n);
            }
            return p(d.hours) + ":" + p(d.minutes) + ":" + p(d.seconds)
                + "." + p(d.milliseconds);
        }

        public function logLine(message:String):void
        {
            var line:String = "[" + stamp() + "] " + message;
            logText += line + "\n";
            if (logText.length > 220000)
            {
                logText = logText.substr(logText.length - 160000);
            }
            logQueue.push(line + "\n");
            if (logQueue.length > 2000)
            {
                logQueue.shift();
            }
            if (config != null && config.logUrl != "")
            {
                flushLogQueue();
            }
        }

        /**
         * Record an uncaught game error. The same message+stack is counted
         * instead of flooding the log every frame; the full text is kept for
         * clipboard export, while the HTTP log receives the first occurrence.
         */
        public function recordError(message:String, stack:String = ""):void
        {
            _errorTotal++;
            var signature:String = message + "\n" + stack;
            var entry:Object = _errorMap[signature];
            if (entry == null)
            {
                entry = {count: 1, firstTick: _frameCount, message: message};
                _errorMap[signature] = entry;
                _errorUnique++;
                logLine("[ERROR] " + message + (stack.length > 0 ? "\n" + stack : ""));
            }
            else
            {
                entry.count = int(entry.count) + 1;
                if (entry.count == 10 || entry.count == 100 || entry.count % 1000 == 0)
                {
                    logLine("[ERROR x" + entry.count + "] " + message);
                }
            }
            _lastErrorShort = message;
            if (stack.length > 0)
            {
                var stackLines:Array = stack.split("\n");
                for (var i:int = 0; i < stackLines.length; i++)
                {
                    var s:String = String(stackLines[i]);
                    if (s.indexOf("at ") >= 0)
                    {
                        _lastErrorShort = message + " | " + s.replace(/^\s+/, "");
                        break;
                    }
                }
            }
            lastDiagUpdate = 0;
        }

        private function startLogTimer():void
        {
            if (logTimer == null)
            {
                logTimer = new Timer(400);
                logTimer.addEventListener(TimerEvent.TIMER, onLogTimer);
                logTimer.start();
            }
            flushLogQueue();
        }

        private function onLogTimer(event:TimerEvent):void
        {
            flushLogQueue();
        }

        private function flushLogQueue():void
        {
            if (config == null || config.logUrl == "" || logQueue.length == 0
                || logLoader != null)
            {
                return;
            }
            var payload:String = logQueue.join("");
            logQueue = [];
            var request:URLRequest = new URLRequest(config.logUrl);
            request.method = "POST";
            request.contentType = "text/plain; charset=utf-8";
            request.data = payload;
            var loader:URLLoader = new URLLoader();
            loader.addEventListener(Event.COMPLETE, onLogComplete);
            loader.addEventListener(flash.events.IOErrorEvent.IO_ERROR, onLogFailed);
            loader.addEventListener(flash.events.SecurityErrorEvent.SECURITY_ERROR, onLogFailed);
            logLoader = loader;
            try
            {
                loader.load(request);
            }
            catch (error:Error)
            {
                logLoader = null;
                logStatus = "save failed";
            }
        }

        private function onLogComplete(event:Event):void
        {
            logLoader = null;
            logStatus = "saved";
            flushLogQueue();
        }

        private function onLogFailed(event:Event):void
        {
            logLoader = null;
            logStatus = "save failed";
        }

        private function copyLog(event:MouseEvent):void
        {
            try
            {
                System.setClipboard(logText);
                _copyStatus = "copied " + logText.length + " chars";
            }
            catch (error:Error)
            {
                _copyStatus = "copy failed: " + error.message;
            }
            lastDiagUpdate = 0;
            updateDiag();
        }

        // -- diagnostics ----------------------------------------------------

        private function buildDiag(stageRef:Stage):void
        {
            diagHost = new Sprite();
            diagHost.mouseEnabled = true;
            diagHost.mouseChildren = true;
            diag = new TextField();
            diag.selectable = true;
            diag.mouseEnabled = true;
            diag.multiline = true;
            diag.wordWrap = true;
            diag.background = true;
            diag.backgroundColor = 0x000000;
            diag.alpha = 0.82;
            diag.defaultTextFormat = new TextFormat("_typewriter", 11, 0x9BE564);
            diag.text = "[gamepad] native " + VERSION;
            diag.width = 538;
            diag.height = 240;
            diagMinimized = config.diagMinimized;
            copyBtn = makeDiagButton("[COPY LOG]", copyLog);
            foldBtn = makeDiagButton("[MINIMIZE]", toggleDiag);
            diagHost.addChild(diag);
            diagHost.addChild(copyBtn);
            diagHost.addChild(foldBtn);
            stageRef.addChild(diagHost);
            stageRef.addEventListener(Event.RESIZE, layoutDiag);
            try
            {
                stageRef.setChildIndex(diagHost, stageRef.numChildren - 1);
            }
            catch (error:Error) { }
            layoutDiag(null);
        }

        private function makeDiagButton(label:String, handler:Function):TextField
        {
            var button:TextField = new TextField();
            button.selectable = false;
            button.mouseEnabled = true;
            button.background = true;
            button.backgroundColor = 0x1F3A1F;
            button.defaultTextFormat = new TextFormat("_typewriter", 11, 0xFFFFFF);
            button.text = label;
            button.width = 120;
            button.height = 18;
            button.addEventListener(MouseEvent.CLICK, handler);
            return button;
        }

        private function destroyDiag():void
        {
            if (diag != null)
            {
                diag = null;
            }
            if (copyBtn != null)
            {
                copyBtn.removeEventListener(MouseEvent.CLICK, copyLog);
                copyBtn = null;
            }
            if (foldBtn != null)
            {
                foldBtn.removeEventListener(MouseEvent.CLICK, toggleDiag);
                foldBtn = null;
            }
            if (stageNow != null)
            {
                stageNow.removeEventListener(Event.RESIZE, layoutDiag);
            }
            if (diagHost != null && diagHost.parent != null)
            {
                diagHost.parent.removeChild(diagHost);
            }
            diagHost = null;
        }

        private function toggleDiag(event:MouseEvent):void
        {
            diagMinimized = !diagMinimized;
            lastDiagUpdate = 0;
            updateDiag();
        }

        private function layoutDiag(event:Event):void
        {
            if (diagHost == null) return;
            diagHost.x = 8;
            diagHost.y = 8;
        }

        private function updateDiag():void
        {
            if (diag == null) return;
            var now:Number = getTimer();
            if (_lastFpsAt == 0)
            {
                _lastFpsAt = now;
                _lastFpsFrames = _frameCount;
            }
            else if (now - _lastFpsAt >= 500)
            {
                _fps = (_frameCount - _lastFpsFrames) * 1000 / (now - _lastFpsAt);
                _lastFpsAt = now;
                _lastFpsFrames = _frameCount;
            }
            if (now - lastDiagUpdate < 100) return;
            lastDiagUpdate = now;

            if (diagMinimized)
            {
                diag.width = 330;
                diag.height = 18;
                diag.text = "[gamepad] " + (device != null ? "ON" : "OFF")
                    + " " + Math.round(_fps) + "Hz errors=" + _errorTotal
                    + " log=" + logStatus;
                if (copyBtn != null) copyBtn.visible = false;
                if (foldBtn != null)
                {
                    foldBtn.visible = true;
                    foldBtn.text = "[EXPAND]";
                    foldBtn.width = 80;
                    foldBtn.x = 338;
                    foldBtn.y = 0;
                }
                return;
            }

            diag.width = 538;
            diag.height = config.diagKeys ? 340 : 280;
            var lines:Array = [];
            lines.push("[gamepad] native v" + VERSION + "  " + status
                + "  errors=" + _errorTotal + " (unique " + _errorUnique + ")");
            lines.push("poll=" + Math.round(_fps) + "Hz  ticks=" + _frameCount
                + "  injected=" + (injector != null ? injector.injectedCount : 0));
            var pressed:Array = [];
            if (button("BUTTON_4")) pressed.push("A");
            if (button("BUTTON_5")) pressed.push("B");
            if (button("BUTTON_6")) pressed.push("X");
            if (button("BUTTON_7")) pressed.push("Y");
            if (button("BUTTON_8")) pressed.push("LB");
            if (button("BUTTON_9")) pressed.push("RB");
            if (button("BUTTON_12")) pressed.push("View");
            if (button("BUTTON_13")) pressed.push("Start");
            if (button("BUTTON_14")) pressed.push("L3");
            if (button("BUTTON_15")) pressed.push("R3");
            lines.push("buttons: " + (pressed.length > 0 ? pressed.join("+") : "-")
                + " | LX=" + axis("AXIS_0").toFixed(2)
                + " LY=" + axis("AXIS_1").toFixed(2));
            lines.push("held: " + (actions != null ? actions.heldSnapshot() : "[]"));
            lines.push("map: A=" + config.describe("attack")
                + "  B=" + config.describe("skill1")
                + "  X=" + config.describe("skill2")
                + "  Y=" + config.describe("skill3"));
            lines.push("dialog skip: Y=" + config.describe("skill3")
                + "  A=" + config.describe("attack"));
            if (_lastErrorShort.length > 0)
            {
                lines.push("last error: " + _lastErrorShort);
            }
            lines.push("log file: " + (config.logFile.length > 0
                ? config.logFile : "(not configured)") + " [" + logStatus + "]");
            if (_copyStatus.length > 0)
            {
                lines.push("copy: " + _copyStatus);
            }
            if (config.diagKeys)
            {
                for (var i:int = 0; i < GamepadConfig.DIAG_ACTIONS.length; i++)
                {
                    var action:String = GamepadConfig.DIAG_ACTIONS[i];
                    lines.push("  " + action + " -> " + config.describe(action));
                }
            }
            if (injector != null && injector.forgingUnsupported)
            {
                lines.push("!! runtime refused forged keyCode");
            }
            diag.text = lines.join("\n");
            if (copyBtn != null)
            {
                copyBtn.visible = true;
                copyBtn.x = 0;
                copyBtn.y = diag.height + 2;
            }
            if (foldBtn != null)
            {
                foldBtn.visible = true;
                foldBtn.text = "[MINIMIZE]";
                foldBtn.width = 100;
                foldBtn.x = 130;
                foldBtn.y = diag.height + 2;
            }
        }
    }
}
