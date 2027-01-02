package speculum.gamepad
{
    import flash.display.Stage;
    import flash.events.Event;
    import flash.events.KeyboardEvent;
    import flash.utils.getTimer;

    /**
     * Turns logical "keys are held down" state into real KeyboardEvents on the
     * game stage.
     *
     * Two problems have to be solved here:
     *
     * 1. ``KeyboardEvent.keyCode`` is a read only getter, so the game ignores any
     *    event we construct. The usual ES5 workaround -
     *    ``Object.defineProperty(event, "keyCode", ...)`` - does NOT work on
     *    Flash Player: its AVM2 has no defineProperty at all (verified on
     *    WIN 32,0,0,465 with core/speculum/test/ProbeMain.as). The way that does
     *    work is InjectedKeyEvent, a ``dynamic`` KeyboardEvent subclass, where an
     *    own property shadows the inherited getter.
     *
     * 2. The game's dash (double tap) detection in base/BaseHero.as relies on
     *    consecutive KEY_DOWN events with the same key code inside a 500 ms
     *    window, i.e. on the OS auto-repeat behaviour it was written against.
     *    Holding a direction on a pad produces a single transition, so we have
     *    to synthesise the repeat ourselves - otherwise walking is fine but
     *    dashing never triggers.
     */
    public class KeyInjector implements IKeySink
    {
        private var _stage:Stage;

        /** keyCode -> getTimer() timestamp of the next synthetic KEY_DOWN. */
        private var _held:Object = {};
        /** keyCode -> how many actions currently hold it via acquire(). */
        private var _refs:Object = {};
        /** keyCode -> getTimer() when the current press started. */
        private var _pressedAt:Object = {};
        /** keyCode -> deferred KEY_UP deadline (short taps held for _minHoldMs). */
        private var _releaseDue:Object = {};
        private var _initialDelay:Number = 400;
        private var _repeatInterval:Number = 45;
        private var _minHoldMs:Number = 50;

        public var injectedCount:int = 0;
        /** Set when the runtime refused to carry a forged key code. */
        public var forgingUnsupported:Boolean = false;

        /**
         * KEY_DOWN runs at -1000 so the game's own stage listener (priority 0)
         * sees the synthetic press in the same frame, ahead of its update pass.
         * KEY_UP runs at +1000 so releases are handled after the game has
         * finished with the frame, mirroring how a real key up would land.
         */
        private static const DOWN_PRIORITY:int = -1000;
        private static const UP_PRIORITY:int = 1000;

        public function KeyInjector(stage:Stage)
        {
            _stage = stage;
        }

        public function setRepeat(initialDelayMs:Number, intervalMs:Number):void
        {
            _initialDelay = initialDelayMs;
            _repeatInterval = intervalMs;
        }

        /**
         * Minimum time a synthetic key stays down, even if the pad button is
         * released immediately. Games that poll at 30 fps lose very short taps
         * when KEY_UP arrives before the next game frame.
         */
        public function setMinHold(ms:Number):void
        {
            _minHoldMs = ms < 0 ? 0 : ms;
        }

        public function isHeld(keyCode:int):Boolean
        {
            return _held[keyCode] != undefined;
        }

        public function heldCount():int
        {
            var count:int = 0;
            for (var key:String in _held)
            {
                count++;
            }
            return count;
        }

        public function heldCodes():Array
        {
            var codes:Array = [];
            for (var key:String in _held)
            {
                codes.push(int(key));
            }
            return codes;
        }

        /**
         * @param repeat emit auto-repeat KEY_DOWNs while held; required for
         *        walking, the S modifier and dash in zmxy3, unnecessary (and
         *        wrong) for skills.
         */
        public function set(keyCode:int, down:Boolean, repeat:Boolean = false):void
        {
            if (keyCode < 0)
            {
                return;
            }
            var wasHeld:Boolean = _held[keyCode] != undefined;
            if (down)
            {
                if (wasHeld)
                {
                    return;
                }
                var now:Number = getTimer();
                _held[keyCode] = repeat ? now + _initialDelay : -1;
                _pressedAt[keyCode] = now;
                delete _releaseDue[keyCode];
                dispatch(keyCode, KeyboardEvent.KEY_DOWN);
            }
            else
            {
                if (!wasHeld)
                {
                    return;
                }
                var pressed:Number = _pressedAt[keyCode] == undefined
                    ? 0
                    : Number(_pressedAt[keyCode]);
                var elapsed:Number = getTimer() - pressed;
                if (_minHoldMs > 0 && elapsed < _minHoldMs)
                {
                    // Keep it down until at least one game poll can see it.
                    _held[keyCode] = -1;
                    _releaseDue[keyCode] = getTimer() + (_minHoldMs - elapsed);
                    trace("[gamepad] short tap " + EKey.describe(keyCode)
                        + " (" + keyCode + "), holding "
                        + Math.round(_minHoldMs - elapsed) + "ms more");
                    return;
                }
                delete _held[keyCode];
                delete _pressedAt[keyCode];
                delete _releaseDue[keyCode];
                dispatch(keyCode, KeyboardEvent.KEY_UP);
            }
        }

        /**
         * Reference counted press for callers where two actions can share one key
         * code.
         *
         * InputActions already pairs its presses and releases per frame, so this
         * is belt and braces: with two actions mapped to the same key (a footgun,
         * but a legal config) a plain set() lets whichever action is released
         * first cut the key out from under the other. Pair acquire with
         * relinquish; the key is only really released when the last holder lets
         * go.
         */
        public function acquire(keyCode:int, repeat:Boolean = false):void
        {
            if (keyCode < 0)
            {
                return;
            }
            var count:int = _refs[keyCode] == undefined ? 0 : int(_refs[keyCode]);
            _refs[keyCode] = count + 1;
            if (count == 0)
            {
                set(keyCode, true, repeat);
            }
        }

        public function relinquish(keyCode:int):void
        {
            if (keyCode < 0 || _refs[keyCode] == undefined)
            {
                return;
            }
            var count:int = int(_refs[keyCode]) - 1;
            if (count <= 0)
            {
                delete _refs[keyCode];
                set(keyCode, false);
            }
            else
            {
                _refs[keyCode] = count;
            }
        }

        /** Emit pending auto-repeats. Call once per frame. */
        public function flush():void
        {
            var now:Number = getTimer();
            var releaseCodes:Array = [];
            for (var pending:String in _releaseDue)
            {
                if (now >= Number(_releaseDue[pending]))
                {
                    releaseCodes.push(pending);
                }
            }
            for (var r:int = 0; r < releaseCodes.length; r++)
            {
                var releaseKey:String = releaseCodes[r];
                delete _releaseDue[releaseKey];
                delete _held[releaseKey];
                delete _pressedAt[releaseKey];
                dispatch(int(releaseKey), KeyboardEvent.KEY_UP);
                trace("[gamepad] deferred release " + EKey.describe(int(releaseKey))
                    + " (" + int(releaseKey) + ")");
            }
            for (var key:String in _held)
            {
                var due:Number = _held[key];
                if (due < 0 || now < due)
                {
                    continue;
                }
                _held[key] = now + _repeatInterval;
                dispatch(int(key), KeyboardEvent.KEY_DOWN);
            }
        }

        /** Release everything - used when the gamepad disconnects or the layer detaches. */
        public function releaseAll():void
        {
            // Clear the reference counts too, otherwise the next acquire() would
            // see a non-zero count and never actually press the key again.
            _refs = {};
            _releaseDue = {};
            _pressedAt = {};
            var codes:Array = heldCodes();
            for (var i:int = 0; i < codes.length; i++)
            {
                delete _held[codes[i]];
                dispatch(codes[i], KeyboardEvent.KEY_UP);
            }
        }

        public function dispatch(keyCode:int, type:String):void
        {
            if (_stage == null)
            {
                return;
            }
            var event:InjectedKeyEvent = new InjectedKeyEvent(type);
            if (!event.forge(keyCode))
            {
                forgingUnsupported = true;
                return;
            }
            var priority:int = type == KeyboardEvent.KEY_DOWN ? DOWN_PRIORITY : UP_PRIORITY;
            _stage.dispatchEvent(event);
            injectedCount++;
        }
    }
}
