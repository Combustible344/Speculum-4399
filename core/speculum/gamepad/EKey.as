package speculum.gamepad
{
    /**
     * Maps human readable key names from gamepad.json to Flash key codes.
     *
     * Flash key codes for letters/digits are their ASCII values, which happens
     * to be exactly what 造梦西游 3 compares against (see the decompiled
     * my/KeyBoardControl.as: A=65, D=68, W=87, S=83, J=74, K=75, L=76, U=85,
     * I=73, O=79, space=32, arrows=37..40).
     */
    public class EKey
    {
        private static const NAMED:Object = {
            "backspace": 8,
            "tab": 9,
            "enter": 13,
            "return": 13,
            "shift": 16,
            "control": 17,
            "ctrl": 17,
            "alt": 18,
            "pause": 19,
            "capslock": 20,
            "escape": 27,
            "esc": 27,
            "space": 32,
            "spacebar": 32,
            "pageup": 33,
            "pagedown": 34,
            "end": 35,
            "home": 36,
            "left": 37,
            "up": 38,
            "right": 39,
            "down": 40,
            "insert": 45,
            "delete": 46,
            "numlock": 144,
            "scrolllock": 145,
            "semicolon": 186,
            "equals": 187,
            "equal": 187,
            "comma": 188,
            "minus": 189,
            "period": 190,
            "slash": 191,
            "backquote": 192,
            "grave": 192,
            "bracketleft": 219,
            "backslash": 220,
            "bracketright": 221,
            "quote": 222,
            "apostrophe": 222
        };

        private static const NAMED_REVERSE:Object = buildReverse();

        private static function buildReverse():Object
        {
            var reverse:Object = {};
            for (var name:String in NAMED)
            {
                // first spelling wins, so "enter" is not overwritten by "return"
                if (reverse[NAMED[name]] == undefined)
                {
                    reverse[NAMED[name]] = name;
                }
            }
            reverse[16] = "shift";
            reverse[17] = "ctrl";
            return reverse;
        }

        /** Resolve "j", "J", "space", "left", "F5" or 74 into a Flash key code, or -1. */
        public static function resolve(value:*):int
        {
            if (value == null)
            {
                return -1;
            }
            if (value is int || value is uint || value is Number)
            {
                return int(value);
            }

            var name:String = String(value);
            if (name.length == 0)
            {
                return -1;
            }

            var lower:String = name.toLowerCase();
            if (NAMED[lower] != undefined)
            {
                return int(NAMED[lower]);
            }

            // F1..F15
            if (lower.charAt(0) == "f")
            {
                var fn:Number = Number(lower.substr(1));
                if (!isNaN(fn) && fn >= 1 && fn <= 15)
                {
                    return 111 + int(fn);
                }
            }

            // a single printable character: ASCII == Flash key code for these
            if (name.length == 1)
            {
                var code:int = name.toUpperCase().charCodeAt(0);
                if (code >= 32 && code <= 126)
                {
                    return code;
                }
            }

            // last resort: a literal number such as "65" or "0x41". Note the
            // isNaN guard: `int(NaN)` is 0 in AS3, so without it a typo like
            // "nosuchkey" would silently map to key code 0 instead of being
            // rejected by the caller.
            var numeric:Number = Number(name);
            if (!isNaN(numeric))
            {
                return int(numeric);
            }
            return -1;
        }

        /** Human readable name for diagnostics; falls back to "#<code>". */
        public static function describe(keyCode:int):String
        {
            if (NAMED_REVERSE[keyCode] != undefined)
            {
                return String(NAMED_REVERSE[keyCode]);
            }
            if (keyCode >= 65 && keyCode <= 90)
            {
                return String.fromCharCode(keyCode);
            }
            if (keyCode >= 48 && keyCode <= 57)
            {
                return String.fromCharCode(keyCode);
            }
            if (keyCode >= 112 && keyCode <= 126)
            {
                return "F" + (keyCode - 111);
            }
            return "#" + keyCode;
        }
    }
}
