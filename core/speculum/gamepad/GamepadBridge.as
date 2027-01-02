package speculum.gamepad
{
    import flash.display.Sprite;
    import flash.display.Stage;
    import flash.events.Event;
    import flash.events.IOErrorEvent;
    import flash.events.MouseEvent;
    import flash.events.ProgressEvent;
    import flash.events.SecurityErrorEvent;
    import flash.events.TimerEvent;
    import flash.net.Socket;
    import flash.net.URLLoader;
    import flash.net.URLRequest;
    import flash.text.TextField;
    import flash.text.TextFormat;
    import flash.utils.ByteArray;
    import flash.utils.Timer;
    import flash.utils.getTimer;

    /**
     * Injected entry point: reads out/gamepad.json, connects to the local
     * XInput bridge and translates controller state into synthetic keyboard
     * events on the game stage.
     *
     * This class is instantiated from
     * speculum.interceptor.SpeculumInterceptorMain, which FFDec's `inject`
     * step grafts into the game SWF *before* its own frame 1 script runs. That
     * matters for two reasons:
     *
     *   - our EnterFrame listener is registered first, so it runs before the
     *     game's per-frame update and the synthetic keys land in the same frame
     *     they were produced;
     *   - KeyInjector dispatches KeyboardEvent.KEY_DOWN with priority -1000,
     *     so the game's own stage listener sees it before anything else.
     *
     * The game's KeyBoardControl listens on the stage (my/KeyBoardControl.as),
     * and BaseHero.__keyBoardDown only reads `keyCode`, so an event with a
     * forged key code is indistinguishable from a real key press as far as the
     * game is concerned.
     *
     * Extends Sprite purely to inherit addEventListener/removeEventListener and
     * `root`; it is deliberately never added to the display list, so it cannot
     * disturb the game's own child indices - the stage keeps dispatching
     * Event.ENTER_FRAME to non-displayed listeners.
     */
    public class GamepadBridge extends Sprite
    {
        public static const VERSION:String = "0.1.0";

        private var config:GamepadConfig;
        private var input:GamepadInput = new GamepadInput();
        private var injector:KeyInjector;
        private var actions:InputActions;
        private var keyProvider:IKeyProvider = null;
        private var keyProviderConfig:String = "";

        private var socket:Socket;
        private var pollTimer:Timer;
        private var connecting:Boolean = false;
        private var connected:Boolean = false;
        private var lastError:String = "";
        private var bytesReceived:int = 0;
        private var status:String = "init";

        private var diag:TextField;
        private var diagHost:Sprite;
        private var lastDiagUpdate:Number = 0;
        /** Set by attach(); stops the async gamepad.json load from overriding it. */
        private var _attachedExplicitly:Boolean = false;
        private var _transitions:Array = [];
        private var _retryTimer:Timer = null;
        private var _retries:int = 0;
        private var _pollingPortFile:Boolean = false;
        private var _portPollTicks:int = 0;
        private var _heartbeatTicks:int = 0;
        private var _frameCount:int = 0;
        private var _dataEvents:int = 0;
        private var _parseAttempts:int = 0;
        private var _tickTimer:Timer = null;
        private var _stageRef:Stage = null;
        private var diagMinimized:Boolean = false;
        private var _fps:Number = 0;
        private var _lastFpsAt:Number = 0;
        private var _lastFpsFrames:int = 0;

        /** Fast timer fallback; socket data events drive input immediately. */
        private static const TICK_INTERVAL_MS:Number = 16;

        /** ~2 s at 24 fps: fast enough to feel immediate, rare enough to be free. */
        private static const PORT_POLL_EVERY_N_FRAMES:int = 48;

        /**
         * The bridge is started before `main.py run` has necessarily published the
         * port, so connecting takes a few attempts. 10 x 2 s comfortably covers the
         * gap without retrying forever if no bridge is coming.
         */
        private static const MAX_RETRIES:int = 10;
        private static const RETRY_INTERVAL_MS:Number = 2000;

        public function GamepadBridge()
        {
            input = new GamepadInput();

            // Axis and button bits are ignored until a real frame arrives, so
            // loading the config asynchronously is safe.
            config = new GamepadConfig();
            actions = new InputActions(config);
            loadConfig();
        }

        /**
         * Start the bridge on a stage the caller already owns, and mount this
         * object so it receives Event.ENTER_FRAME.
         *
         * WHY THIS IS THE ENTRY POINT: the gamepad layer used to rely on FFDec's
         * `inject` step constructing it inside the game SWF. It never did, and
         * could not: the injector only recognises three hardcoded class names
         * (SpeculumInterceptorLoader, SpeculumInterceptorURLLoader,
         * SpeculumInterceptorExternalInterface - visible in
         * me.constfold.speculum.Main$Companion.inject) and substitutes them for
         * the game's own `new Loader()` / `new URLLoader()` / ExternalInterface
         * calls. Any other injected class is present in the ABC blocks but is
         * never instantiated, which looks exactly like "the pad does nothing".
         *
         * Main.swf is fully under our control and provably runs, so its
         * SpeculumLoader now owns startup. The game's stage is passed in, and
         * dispatching synthetic KeyboardEvents on it works because the game SWF
         * is loaded into ApplicationDomain.currentDomain - the same domain, so
         * stage and KeyboardEvent types are shared.
         */
        public function attach(stageNow:Stage, port:int = -1, host:String = null):void
        {
            disposing();
            // Production attach(stage) must still accept the asynchronous
            // gamepad.json config (including the game-key provider). Only an
            // explicitly supplied port/host (used by test harnesses) locks it.
            _attachedExplicitly = port >= 0 || host != null;
            config.enabled = true;
            config.host = host == null ? config.host : host;
            if (port >= 0)
            {
                config.port = port;
            }
            onStage(stageNow);
            trace("[gamepad] attach(): stage=" + stageNow
                  + " stageChildren=" + stageNow.numChildren
                  + " injector=" + (injector != null)
                  + " diag=" + config.diag
                  + " port=" + config.port
                  + " enabled=" + config.enabled);
            try
            {
                stageNow.addChild(this);
            }
            catch (error:Error)
            {
                trace("[gamepad] attach(): addChild failed: " + error.message);
            }
        }

        private function onStage(stageNow:Stage):void
        {
            _stageRef = stageNow;
            injector = new KeyInjector(stageNow);
            applyConfig();

            // Driven by a Timer, NOT Event.ENTER_FRAME.
            //
            // Main.swf is a single-frame movie, and its timeline does not advance
            // the way a multiframe one does: an ENTER_FRAME listener registered on
            // the stage is accepted but never dispatched, which is silent and made
            // "connected but no keys ever pressed" look like a socket problem. A
            // Timer fires regardless of timeline state, and at the game's own 24
            // fps it is equivalent for reading input.
            _tickTimer = new Timer(TICK_INTERVAL_MS);
            _tickTimer.addEventListener(TimerEvent.TIMER, onTick);
            _tickTimer.start();

            trace("[gamepad] onStage(): timer started at " + TICK_INTERVAL_MS + "ms, diag="
                  + config.diag + " port=" + config.port);

            if (config.enabled && config.port > 0)
            {
                connect();
            }
            else if (config.port <= 0)
            {
                status = "waiting for port";
            }
        }

        private function onTick(event:TimerEvent):void
        {
            _frameCount++;
            // Unconditional on the first few ticks and then periodic: if neither
            // appears, the runtime is not delivering Timer callbacks at all, which
            // is a completely different problem from "no pad input".
            if (_frameCount <= 3 || _frameCount % 60 == 0)
            {
                trace("[gamepad] tick=" + _frameCount + " injector=" + (injector != null)
                      + " status=" + status + " buttons=" + input.buttonHex());
            }
            onFrame(null);
        }

        /**
         * Start the bridge with no stage discovery and no gamepad.json, letting a
         * test dictate both. Used by core/speculum/test/PadProbeMain.as, which
         * drives this class with scripted frames from a fake bridge so the pad ->
         * key mapping and the press/release ordering can be checked without a
         * controller and without launching the game. Production code calls
         * attach(stage) instead.
         */
        public function attachForTest(stageNow:Stage, port:int, host:String = "127.0.0.1", diag:Boolean = false):void
        {
            disposing();
            _attachedExplicitly = true;
            config.enabled = true;
            config.port = port;
            config.host = host;
            config.diag = diag;
            onStage(stageNow);
        }

        /**
         * Exposed for the same test seam: the probe reports its findings back
         * over the bridge socket instead of opening a second connection, since
         * a projector opening one outbound socket at the end of its life proved
         * unreliable.
         */
        public function get bridgeSocket():Socket
        {
            return socket;
        }

        /** Most recent raw pad button mask, for test telemetry. */
        public function get lastButtonMask():int
        {
            return input == null ? -1 : input.buttons;
        }

        /**
         * Connection state transitions, for test telemetry.
         *
         * A reconnect calls releaseAll(), which the player experiences as the
         * character suddenly letting go of everything mid-combo, so it is worth
         * being able to see when and why it happened.
         */
        public function get transitionLog():Array
        {
            return _transitions;
        }

        private function logTransition(event:String):void
        {
            if (_transitions.length < 64)
            {
                _transitions.push(getTimer() + "ms " + event
                                  + " frames=" + (input == null ? 0 : input.frameCount));
            }
        }

        /**
         * Push config-dependent settings into the collaborators.
         *
         * Must be called both when the stage appears and whenever a new config
         * object is installed: `config = GamepadConfig.parse(...)` REPLACES the
         * object, so InputActions would otherwise keep reading a stale key table,
         * and the repeat timings from gamepad.json would never take effect.
         */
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
            if (actions != null)
            {
                // Tie key tracing to diagKeys OR diag: gamepad.json may not be
                // reachable at all (the game SWF's loader interceptor rewrites
                // relative URLs through the 4399 proxy), in which case the built-in
                // defaults are used and diagKeys is false. Without keys traceable in
                // that case, "no input" and "no visibility" look identical.
                actions.traceKeys = config.diagKeys || config.diag;
                configureKeyProvider();
                if (config.diag)
                {
                    if (diagHost == null && _stageRef != null)
                    {
                        buildDiag(_stageRef);
                    }
                }
                else if (diagHost != null)
                {
                    destroyDiag();
                }
                trace("[gamepad] config applied: diagKeys=" + config.diagKeys
                      + " traceKeys=" + actions.traceKeys
                      + " diag=" + config.diag
                      + " port=" + config.port
                      + " keyProvider=" + config.gameKeyProvider
                      + " delay=" + config.repeatInitialDelayMs
                      + " interval=" + config.repeatIntervalMs);
            }
        }

        /**
         * Select the optional game-key adapter without coupling the bridge to
         * a particular game. New engines can add a provider class with the
         * same IKeyProvider contract.
         */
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

        private function resolveStage():Stage
        {
            try
            {
                var rootRef:* = root;
                if (rootRef != null && rootRef.stage != null)
                {
                    return rootRef.stage as Stage;
                }
            }
            catch (error:Error)
            {
                // root is not reachable yet during early frame 1
            }
            return null;
        }

        // -- config ---------------------------------------------------------

        private function describeMappingCount():int
        {
            var count:int = 0;
            for (var action:String in config.keys)
            {
                count++;
            }
            return count;
        }

        private function loadConfig():void
        {
            if (_attachedExplicitly)
            {
                return;
            }
            // URLRequest + local URLLoader, matching what
            // speculum.interceptor.SpeculumInterceptorURLLoader does with
            // game.json, and for the same reason: the game SWF's loader class is
            // replaced by that interceptor, so anything the GAME loads gets its
            // relative URL rewritten to the local proxy. That proxy serves the 4399
            // CDN, not our out/ directory, so a request routed through it 404s.
            // Going through URLRequest here keeps gamepad.json on the filesystem
            // path next to Main.swf.
            var request:URLRequest = new URLRequest("gamepad.json");
            var loader:URLLoader = new URLLoader();
            loader.addEventListener(Event.COMPLETE, onConfigLoaded);
            loader.addEventListener(IOErrorEvent.IO_ERROR, onConfigFailed);
            loader.addEventListener(SecurityErrorEvent.SECURITY_ERROR, onConfigFailed);
            try
            {
                loader.load(request);
            }
            catch (error:Error)
            {
                onConfigFailed(null);
            }
        }

        /**
         * Read the live port the bridge published.
         *
         * Cheap on purpose so it can be called every frame: the document is
         * minted once and reused, which avoids the allocation churn (and the
         * abandoned loaders) of reusing loadConfig() as a poll.
         */
        private function pollPortFile():void
        {
            if (_pollingPortFile)
            {
                return;
            }
            _pollingPortFile = true;
            var loader:URLLoader = new URLLoader();
            loader.addEventListener(Event.COMPLETE, onPortFileLoaded);
            loader.addEventListener(IOErrorEvent.IO_ERROR, onPortFileFailed);
            loader.addEventListener(SecurityErrorEvent.SECURITY_ERROR, onPortFileFailed);
            try
            {
                loader.load(new URLRequest(config.portFile + "?t=" + getTimer()));
            }
            catch (error:Error)
            {
                _pollingPortFile = false;
            }
        }

        private function onPortFileLoaded(event:Event):void
        {
            _pollingPortFile = false;
            var published:int = int(String(event.target.data).replace(/\s+/g, ""));
            if (published <= 0 || published == config.port)
            {
                return;
            }
            logTransition("port file says " + published + " (had " + config.port + ")");
            config.port = published;
            if (!connected && !connecting)
            {
                connect();
            }
        }

        private function onPortFileFailed(event:Event):void
        {
            _pollingPortFile = false;
        }

        private function onConfigLoaded(event:Event):void
        {
            trace("[gamepad] gamepad.json COMPLETE (" + String(event.target.data).length + " chars)");
            if (_attachedExplicitly)
            {
                // attach() owns the configuration; a late gamepad.json load must
                // not reconnect us to the wrong port mid-test.
                return;
            }
            try
            {
                config = GamepadConfig.parse(JSON.parse(event.target.data));
            }
            catch (error:Error)
            {
                trace("[gamepad] gamepad.json is not valid JSON: " + error.message);
                return;
            }
            trace("[gamepad] gamepad.json loaded: port=" + config.port
                  + " diag=" + config.diag + " diagKeys=" + config.diagKeys
                  + " mappingEntries=" + describeMappingCount());
            applyConfig();
            if (injector != null)
            {
                if (config.enabled && config.port > 0 && !connected && !connecting)
                {
                    connect();
                }
            }
        }

        private function onConfigFailed(event:Event):void
        {
            // No gamepad.json reachable: fall back to the built-in 造梦西游 3
            // defaults already present in config.keys, and rely on the port file
            // for the port. Worth tracing, because a silent failure here means the
            // user's remap is ignored with no visible symptom beyond "my keys do
            // nothing".
            trace("[gamepad] gamepad.json unavailable; using built-in defaults");
        }
        // -- socket ---------------------------------------------------------

        private function connect():void
        {
            disposing();
            connecting = true;
            connected = false;
            lastError = "";
            status = "connecting " + config.host + ":" + config.port;
            logTransition("connect() " + config.host + ":" + config.port);

            socket = new Socket();
            socket.addEventListener(Event.CONNECT, onConnect);
            socket.addEventListener(ProgressEvent.SOCKET_DATA, onSocketData);
            socket.addEventListener(Event.CLOSE, onClose);
            socket.addEventListener(IOErrorEvent.IO_ERROR, onSocketError);
            socket.addEventListener(SecurityErrorEvent.SECURITY_ERROR, onSecurityError);
            try
            {
                socket.connect(config.host, config.port);
            }
            catch (error:Error)
            {
                onSocketError(null);
            }
        }

        /**
         * Retry a failed connection, re-reading gamepad.json each time.
         *
         * This is a race, not paranoia: Main.swf starts the bridge as soon as the
         * game is loaded, while `main.py run` may still be writing the port into
         * gamepad.json. A single attempt would silently latch onto a stale port
         * and the pad would simply never work.
         */
        private function scheduleReconnect():void
        {
            if (_attachedExplicitly)
            {
                // A test dictated the port; retrying is the test's business.
                return;
            }
            if (_retries >= MAX_RETRIES)
            {
                status = "gave up after " + _retries + " attempts";
                return;
            }
            _retries++;
            if (_retryTimer != null)
            {
                _retryTimer.stop();
            }
            _retryTimer = new Timer(RETRY_INTERVAL_MS, 1);
            _retryTimer.addEventListener("timer", onRetryTick);
            _retryTimer.start();
        }

        private function onRetryTick(event:Event):void
        {
            if (connected || connecting)
            {
                return;
            }
            // Pick up a freshly published port before trying again.
            pollPortFile();
            loadConfig();
        }

        private function disposing():void
        {
            destroyDiag();
            _stageRef = null;
            if (pollTimer != null)
            {
                pollTimer.stop();
                pollTimer = null;
            }
            if (_tickTimer != null)
            {
                _tickTimer.stop();
                _tickTimer.removeEventListener(TimerEvent.TIMER, onTick);
                _tickTimer = null;
            }
            if (socket != null)
            {
                try
                {
                    socket.close();
                }
                catch (error:Error)
                {
                }
                socket = null;
            }
        }

        private function onConnect(event:Event):void
        {
            connecting = false;
            connected = true;
            _retries = 0;
            status = "connected";
            logTransition("CONNECTED");
            trace("[gamepad] connected to the bridge on port " + config.port);
            // Data that arrived while the connection was being established does
            // NOT raise a SOCKET_DATA event, and the poll timer can be throttled
            // to a crawl in a background window. Reading once here is what gets
            // input flowing immediately instead of waiting for the next packet.
            pollSocket();
            pumpKeys();
            // Belt and braces: this timer can be throttled to a crawl in a
            // background window, which is why onSocketData also pumps. Keeping
            // both means input still flows if either mechanism stalls.
            pollTimer = new Timer(config.pollIntervalMs > 0 ? config.pollIntervalMs : 8);
            pollTimer.addEventListener("timer", onPoll);
            pollTimer.start();
        }

        private function onPoll(event:Event):void
        {
            pollSocket();
            pumpKeys();
        }

        /** Drain the socket into the frame parser. Safe to call when idle. */
        /**
         * First few bytes of a chunk as hex, for diagnosing a parser that sees
         * bytes but recognises no frames.
         */
        private function byteHex(chunk:ByteArray):String
        {
            var out:String = "";
            var count:int = Math.min(4, chunk.length);
            for (var i:int = 0; i < count; i++)
            {
                var v:int = chunk[i] & 0xFF;
                var hex:String = v.toString(16).toUpperCase();
                if (hex.length < 2)
                {
                    hex = "0" + hex;
                }
                out += hex;
            }
            return out;
        }

        private function pollSocket():void
        {
            if (socket == null)
            {
                return;
            }
            try
            {
                var available:int = socket.bytesAvailable;
                if (available <= 0)
                {
                    return;
                }
                var chunk:ByteArray = new ByteArray();
                socket.readBytes(chunk, 0, available);
                bytesReceived += available;
                var before:int = input.frameCount;
                // Process EVERY frame in this chunk, not only the last state.
                // TCP/Flash can coalesce several 14-byte frames into one read;
                // a quick A tap whose down+up arrived together used to vanish
                // before pumpKeys() ever saw the pressed state.
                input.feed(chunk, function():void { pumpKeys(); });
                if (config.diag)
                {
                    // A silent parse failure is the single most confusing state:
                    // bytes arrive, nothing happens, and no layer reports why.
                    _parseAttempts++;
                    if (_parseAttempts <= 5 || _parseAttempts % 50 == 0)
                    {
                        trace("[gamepad] fed " + available + "B first=0x"
                              + byteHex(chunk) + " -> +" + (input.frameCount - before)
                              + " frames (total " + input.frameCount + ")"
                              + " status=" + status);
                    }
                }
            }
            catch (error:Error)
            {
                lastError = "read: " + error.message;
            }
        }

        /**
         * Translate the current input into key events.
         *
         * Split out from onFrame so the socket path can call it too: dispatching
         * on data arrival decouples input from the frame rate, and the repeat
         * timing that does need a clock is handled inside KeyInjector.flush().
         */
        private function pumpKeys():void
        {
            if (injector == null)
            {
                return;
            }
            injector.flush();
            apply(directionState());
        }

        private function onSocketData(event:ProgressEvent):void
        {
            var available:int = socket == null ? 0 : socket.bytesAvailable;
            if (available <= 0)
            {
                return;
            }
            status = "data (" + available + "B)";
            _dataEvents++;
            // Parse and dispatch HERE, not only on the timer tick.
            //
            // Socket data arrives as an event when the OS delivers it, and is not
            // subject to the frame/timer throttling Flash Player applies to
            // background windows. Driving input from the data itself means the pad
            // keeps working even when the tick rate collapses, which is exactly the
            // situation where a player is most likely to think it is broken.
            pollSocket();
            pumpKeys();
            if (_dataEvents <= 5 || _dataEvents % 20 == 0)
            {
                trace("[gamepad] dataEvent#" + _dataEvents + " avail=" + available
                      + " read=" + bytesReceived
                      + " frames=" + input.frameCount + " buttons=" + input.buttonHex()
                      + " injected=" + injector.injectedCount);
            }
        }

        private function onClose(event:Event):void
        {
            connected = false;
            connecting = false;
            status = "closed by bridge";
            logTransition("CLOSED by bridge -> releaseAll");
            releaseAll();
            scheduleReconnect();
        }

        private function onSocketError(event:Event):void
        {
            connecting = false;
            connected = false;
            lastError = "connect failed - is a bridge running on port " + config.port + "?";
            status = "error";
            logTransition("IO_ERROR retry=" + _retries);
            scheduleReconnect();
        }

        private function onSecurityError(event:Event):void
        {
            connecting = false;
            connected = false;
            lastError = "socket blocked by Flash security sandbox";
            status = "error";
            logTransition("SECURITY_ERROR");
            // A sandbox refusal will not fix itself by trying again.
        }

        // -- per frame ------------------------------------------------------

        private function onFrame(event:Event):void
        {
            if (injector == null)
            {
                return;
            }
            pumpKeys();
            // While there is no bridge yet, watch for the port it publishes. This
            // is the common case on startup: Main.swf is live before `main.py run`
            // has finished writing out/gamepad.json.
            if (!connected && !connecting)
            {
                _portPollTicks++;
                if (_portPollTicks >= PORT_POLL_EVERY_N_FRAMES)
                {
                    _portPollTicks = 0;
                    pollPortFile();
                }
            }
            if (config.diag)
            {
                updateDiag();
            }
            // Heartbeat while diagKeys is on: without it, "connected but no keys"
            // is indistinguishable from "no frames arriving" or "frames arriving
            // with an empty button mask", which are very different bugs.
            if (config.diag && config.diagKeys)
            {
                _heartbeatTicks++;
                if (_heartbeatTicks >= 120)
                {
                    _heartbeatTicks = 0;
                    trace("[gamepad] hb frames=" + input.frameCount
                          + " bytes=" + bytesReceived
                          + " buttons=" + input.buttonHex()
                          + " injected=" + injector.injectedCount
                          + " held=" + actions.heldSnapshot()
                          + " status=" + status);
                }
            }
        }

        private function directionState():Object
        {
            var stick:Number = config.stickThreshold;
            var padStick:Number = config.padStickThreshold;

            var left:Boolean = input.dpadLeft || input.lx < -stick;
            var right:Boolean = input.dpadRight || input.lx > stick;
            var up:Boolean = input.dpadUp || input.ly > stick;
            var down:Boolean = input.dpadDown || input.ly < -stick;

            // "cardinal only" while a diagonal is held: the default zmxy3
            // mapping puts the jump (W) on up and the dash on a double tapped
            // up, so a diagonal stick push must not silently start jumping.
            var diagonal:Boolean = (left || right) && (up || down);
            if (config.cardinalOnlyDiagonals && diagonal && !input.dpadUp && !input.dpadDown)
            {
                var strong:Boolean = Math.abs(input.lx) >= padStick || Math.abs(input.ly) >= padStick;
                if (!strong)
                {
                    if (Math.abs(input.lx) >= Math.abs(input.ly))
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

            return {
                left: left,
                right: right,
                up: up,
                down: down
            };
        }

        /**
         * Pad bits -> logical actions. Split in two because the ORDER in which
         * synthetic presses land matters: BaseHero re-evaluates
         * `keyarray.join("")` immediately after every KEY_DOWN, so a direction
         * and an attack pressed in the same frame produce a different combo
         * depending on which event is dispatched first (`"1010"` = S+J is a
         * downward slash, `"0101"` = J+S is something else entirely).
         *
         * Attack/skill buttons are therefore pressed first and released last.
         * On a real pad S and J are separate fingers and can be hit in the same
         * frame; a keyboard physically cannot, but this reproduces the intended
         * "hold the modifier, then attack" reading rather than leaving it to
         * object key iteration order.
         */
        private function apply(direction:Object):void
        {
            if (injector == null)
            {
                return;
            }
            if (keyProvider != null)
            {
                keyProvider.sync(config);
            }
            actions.dispatch(injector, direction, {
                attack: input.a,
                skill1: input.b,
                skill2: input.x,
                skill3: input.y,
                skill4: input.lb,
                skill5: input.rb,
                skill6: input.start,
                start: input.back,
                back: input.lthumb,
                swap: input.lthumb,
                pick: input.rthumb
            });
        }

        private function releaseAll():void
        {
            if (injector != null)
            {
                injector.releaseAll();
            }
        }

        // -- diagnostics overlay --------------------------------------------

        /** Call from a debug harness: injects a key code as if a pad sent it. */
        public function testKey(keyCode:int):void
        {
            if (injector == null)
            {
                return;
            }
            injector.dispatch(keyCode, "keyDown");
            injector.dispatch(keyCode, "keyUp");
        }

        public function get keyInjector():KeyInjector
        {
            return injector;
        }

        private function buildDiag(stageNow:Stage):void
        {
            diagHost = new Sprite();
            diagHost.mouseEnabled = true;
            diagHost.mouseChildren = true;

            diag = new TextField();
            diag.selectable = false;
            diag.mouseEnabled = true;
            diag.multiline = true;
            diag.wordWrap = false;
            diag.background = true;
            diag.backgroundColor = 0x000000;
            diag.alpha = 0.78;
            diag.defaultTextFormat = new TextFormat("_typewriter", 11, 0x9BE564);
            diag.text = "[gamepad] " + VERSION + " booting";
            diag.width = 480;
            diag.height = 160;
            diag.addEventListener(MouseEvent.CLICK, toggleDiag);
            diagMinimized = config.diagMinimized;

            diagHost.addChild(diag);
            stageNow.addChild(diagHost);
            stageNow.addEventListener(Event.RESIZE, layoutDiag);
            try
            {
                // Above the game's own overlay layers, which sit well under this.
                stageNow.setChildIndex(diagHost, stageNow.numChildren - 1);
            }
            catch (error:Error)
            {
            }
            layoutDiag(null);
        }

        private function destroyDiag():void
        {
            if (diag != null)
            {
                diag.removeEventListener(MouseEvent.CLICK, toggleDiag);
                diag = null;
            }
            if (_stageRef != null)
            {
                _stageRef.removeEventListener(Event.RESIZE, layoutDiag);
            }
            if (diagHost != null && diagHost.parent != null)
            {
                diagHost.parent.removeChild(diagHost);
            }
            diagHost = null;
        }

        /** Click the overlay to switch between compact one-line and full info. */
        private function toggleDiag(event:MouseEvent):void
        {
            diagMinimized = !diagMinimized;
            lastDiagUpdate = 0;
            updateDiag();
        }

        private function layoutDiag(event:Event):void
        {
            if (diagHost == null)
            {
                return;
            }
            diagHost.x = 8;
            diagHost.y = 8;
        }

        private function updateDiag():void
        {
            if (diag == null)
            {
                return;
            }
            var now:Number = getTimer();
            if (_lastFpsAt == 0)
            {
                _lastFpsAt = now;
                _lastFpsFrames = input.frameCount;
            }
            else if (now - _lastFpsAt >= 500)
            {
                _fps = (input.frameCount - _lastFpsFrames) * 1000 / (now - _lastFpsAt);
                _lastFpsAt = now;
                _lastFpsFrames = input.frameCount;
            }
            if (now - lastDiagUpdate < 100)
            {
                return;
            }
            lastDiagUpdate = now;

            if (diagMinimized)
            {
                diag.width = 330;
                diag.height = 18;
                diag.text = "[gamepad] " + (connected ? "ON" : "OFF")
                    + " " + Math.round(_fps) + "fps"
                    + " | click to expand";
                return;
            }

            diag.width = 480;
            diag.height = config.diagKeys ? 250 : 170;
            var lines:Array = [];
            lines.push("[gamepad] v" + VERSION + " " + config.host + ":" + config.port
                + " " + status + "  (click to minimize)");
            lines.push(
                "link: " + (connected ? "UP" : (connecting ? "connecting" : "DOWN"))
                + "   fps=" + Math.round(_fps)
                + "   frames=" + input.frameCount
                + "  bytes=" + bytesReceived
                + "  injected=" + injector.injectedCount
            );
            lines.push("pad: buttons=" + input.buttonHex()
                + "  LX=" + input.lx + " LY=" + input.ly
                + "  LT=" + input.lt + " RT=" + input.rt);
            lines.push("held: " + actions.heldSnapshot());
            lines.push("map: A=" + config.describe("attack")
                + "  B=" + config.describe("skill1")
                + "  X=" + config.describe("skill2")
                + "  Y=" + config.describe("skill3"));
            if (config.diagKeys)
            {
                for (var i:int = 0; i < GamepadConfig.DIAG_ACTIONS.length; i++)
                {
                    var action:String = GamepadConfig.DIAG_ACTIONS[i];
                    lines.push("  " + action + " -> " + config.describe(action));
                }
            }
            if (injector.forgingUnsupported)
            {
                lines.push("!! runtime refused a forged keyCode - see tests/probe");
            }
            else if (lastError.length > 0)
            {
                lines.push("!! " + lastError);
            }
            diag.text = lines.join("\n");
        }
    }
}
