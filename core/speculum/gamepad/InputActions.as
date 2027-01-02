package speculum.gamepad
{
    /**
     * Translates held pad state into key presses, in an order that produces the
     * combos the game expects.
     *
     * Why order matters: BaseHero.__keyBoardDown does
     *
     *     this.keyarray[_loc2_] = 1;
     *     ...
     *     this.executeKeyCode();      // myKeyDown(this.keyarray.join(""))
     *
     * i.e. it re-evaluates the 4 character mask after EVERY press, and
     * export/hero/Role1.as#myKeyDown switches on that string. For the player 1
     * key set [S(83), J(74), K(75), W(87)]:
     *
     *     "0010" = W             jump
     *     "0100" = J             normal attack
     *     "1000" = S             matches nothing, harmless
     *     "1010" = S + J         downward slash
     *
     * The modifier therefore has to be held BEFORE the attack is pressed:
     * pressing S first gives "1000" (ignored) and then "1010" (the slash the
     * player asked for), whereas pressing J first gives "0100" - a plain attack -
     * and only then "1010", firing TWO moves for one button press.
     *
     * So directions are pressed first and released last, which is the opposite of
     * what a naive "attacks are the important input" reading suggests. On a
     * keyboard this cannot arise (one key per event); on a pad it can, because
     * the modifier and the attack are two fingers that may move in the same
     * frame. Getting it backwards is invisible in a status line and only shows up
     * as "the controller sometimes does two things at once".
     *
     * Keeping this in a class with no socket, no stage and no timer is what makes
     * it testable - see core/speculum/test/InputActionsProbeMain.as.
     */
    public class InputActions
    {
        private var _config:GamepadConfig;
        /** keyCode -> true while this class holds it down. */
        private var _held:Object = {};
        /** Set by the caller to emit a trace on every key state change. */
        public var traceKeys:Boolean = false;
        /**
         * Optional observer called as (kind, keyCode, action) for every logical
         * press/release. GamepadBridge uses it for the diagnostic log file.
         */
        public var onKeyChange:Function = null;

        public function InputActions(config:GamepadConfig)
        {
            _config = config;
        }

        /**
         * Re-point at a new config object.
         *
         * GamepadBridge swaps its config wholesale when gamepad.json finishes
         * loading, so holding the original reference would silently keep using
         * the built-in defaults and ignore the user's remap.
         */
        public function setConfig(config:GamepadConfig):void
        {
            _config = config;
        }

        /**
         * @param direction {left, right, up, down} booleans
         * @param attacks   {attack, skill1, ...} booleans
         */
        public function dispatch(sink:IKeySink, direction:Object, attacks:Object):void
        {
            press(sink, direction);
            press(sink, attacks);
            release(sink, attacks);
            release(sink, direction);
        }

        /**
         * Every key this class has pressed and not yet released.
         *
         * Exists so the one thing that cannot be observed from a status line -
         * "did a synthetic key actually reach the game" - is answerable from a
         * Flash trace log. Also folds beautifully into the diagnostics overlay.
         */
        public function heldSnapshot():String
        {
            var codes:Array = [];
            for (var action:String in _held)
            {
                var heldCodes:Array = _held[action] as Array;
                for (var i:int = 0; i < heldCodes.length; i++)
                {
                    codes.push(EKey.describe(int(heldCodes[i])));
                }
            }
            codes.sort();
            return "[" + codes.join(" ") + "]";
        }

        private function press(sink:IKeySink, actions:Object):void
        {
            for (var action:String in actions)
            {
                if (!Boolean(actions[action]) || _held[action] != undefined)
                {
                    continue;
                }
                var codes:Array = _config.keyCodes(action);
                if (codes.length == 0)
                {
                    continue;
                }
                var repeat:Boolean = _config.shouldRepeat(action);
                _held[action] = codes;
                for (var i:int = 0; i < codes.length; i++)
                {
                    var code:int = int(codes[i]);
                    if (traceKeys)
                    {
                        trace("[gamepad] press " + EKey.describe(code) + " (" + code + ") for " + action);
                    }
                    sink.acquire(code, repeat);
                    if (onKeyChange != null)
                    {
                        onKeyChange("down", code, action);
                    }
                }
            }
        }

        private function release(sink:IKeySink, actions:Object):void
        {
            for (var action:String in actions)
            {
                if (Boolean(actions[action]) || _held[action] == undefined)
                {
                    continue;
                }
                var codes:Array = _held[action] as Array;
                delete _held[action];
                for (var i:int = 0; i < codes.length; i++)
                {
                    var code:int = int(codes[i]);
                    if (traceKeys)
                    {
                        trace("[gamepad] release " + EKey.describe(code) + " (" + code + ") for " + action);
                    }
                    sink.relinquish(code);
                    if (onKeyChange != null)
                    {
                        onKeyChange("up", code, action);
                    }
                }
            }
        }
    }
}
