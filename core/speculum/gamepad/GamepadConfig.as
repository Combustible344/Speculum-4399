package speculum.gamepad
{
    /**
     * Contents of out/gamepad.json, written by `main.py init` / `run`.
     *
     * Shape (every field optional):
     *
     * {
     *   "enabled": true,
     *   "port": 49721,
     *   "pollIntervalMs": 8,
     *   "diag": true,
     *   "diagKeys": false,
     *   "stickThreshold": 12000,
     *   "padStickThreshold": 20000,
     *   "repeat": { "initialDelayMs": 400, "intervalMs": 45 },
     *   "mapping": {
     *     "left":  { "key": "a", "repeat": true },
     *     "right": { "key": "d", "repeat": true },
     *     ...
     *   }
     * }
     */
    public class GamepadConfig
    {
        /** action name -> key code */
        public var keys:Object = {};
        /** action name -> Array of key codes (one action may press several keys) */
        public var keyLists:Object = {};
        /** action name -> Boolean, emit auto-repeat while held */
        public var repeats:Object = {};
        /** action name -> the raw key name, kept for the diagnostics overlay */
        public var names:Object = {};

        public var enabled:Boolean = true;
        public var host:String = "127.0.0.1";
        public var port:int = 0;
        /**
         * Relative URL holding the live port, written by the Python bridge the
         * moment it binds.
         *
         * Needed because the OS picks the port, so it changes every run, and
         * Main.swf may ask for the bridge before `main.py run` has rewritten
         * out/gamepad.json with it. This file is never stale.
         */
        public var portFile:String = "gamepad.port";
        public var pollIntervalMs:int = 8;
        public var diag:Boolean = false;
        public var diagKeys:Boolean = false;
        public var diagMinimized:Boolean = false;
        /** Optional local HTTP endpoint that persists diagnostic log lines. */
        public var logUrl:String = "";
        /** Absolute path shown in the panel and written by the log endpoint. */
        public var logFile:String = "";
        /** Keep synthetic keys down this long so 30 fps games see short taps. */
        public var minKeyHoldMs:Number = 50;
        /**
         * Optional adapter that mirrors the game's own key-binding table into
         * this config at runtime. Empty = only the static mapping below.
         * Built-in: "nitrome" (com.nitrome.game.Key.custom, player 1 or 2).
         */
        public var gameKeyProvider:String = "";
        public var gameKeyClass:String = "com.nitrome.game.Key";
        public var gameKeyPlayer:int = 1;
        public var stickThreshold:Number = 7000;
        public var padStickThreshold:Number = 16000;
        /** Legacy zmxy3 behavior: suppress the weaker axis on diagonals. */
        public var cardinalOnlyDiagonals:Boolean = false;
        public var repeatInitialDelayMs:Number = 400;
        public var repeatIntervalMs:Number = 45;

        /**
         * Built-in fallback used when gamepad.json is missing or unreadable, so
         * a stale out/ directory still gets a working pad instead of dead code.
         *
         * Fallback defaults for Double Edged (双刃战士, 4399) player 1 using
         * the common WASD + J/K layout. When a gameKeyProvider is configured
         * the runtime reads the game's live key-binding table and overrides
         * these with whatever the player has actually bound in the game.
         */
        public static const DEFAULT_MAPPING:Object = {
            "left": {"key": "a"},
            "right": {"key": "d"},
            "up": {"key": "w"},
            "down": {"key": "s"},
            "attack": {"key": "j"},
            "skill1": {"key": "k"},
            "skill2": {"keys": ["j", "k"]},
            "skill3": {"key": "space"},
            "skill6": {"key": "escape"},
            "start": {"key": "enter"},
            "back": {"key": "escape"}
            // Physical mapping: A=attack, B=skill1, X=skill2, Start=skill6,
            // View=start, L3=back. Unlisted actions stay unbound.
        };

        public function GamepadConfig()
        {
            applyMapping(DEFAULT_MAPPING);
        }

        public static function parse(json:Object):GamepadConfig
        {
            var config:GamepadConfig = new GamepadConfig();
            if (json == null)
            {
                return config;
            }

            if (json.enabled != undefined)
            {
                config.enabled = Boolean(json.enabled);
            }
            if (json.host != undefined)
            {
                config.host = String(json.host);
            }
            if (json.port != undefined)
            {
                config.port = int(json.port);
            }
            if (json.portFile != undefined)
            {
                config.portFile = String(json.portFile);
            }
            if (json.pollIntervalMs != undefined)
            {
                config.pollIntervalMs = int(json.pollIntervalMs);
            }
            if (json.diag != undefined)
            {
                config.diag = Boolean(json.diag);
            }
            if (json.diagKeys != undefined)
            {
                config.diagKeys = Boolean(json.diagKeys);
            }
            if (json.diagMinimized != undefined)
            {
                config.diagMinimized = Boolean(json.diagMinimized);
            }
            if (json.logUrl != undefined)
            {
                config.logUrl = String(json.logUrl);
            }
            if (json.logFile != undefined)
            {
                config.logFile = String(json.logFile);
            }
            if (json.minKeyHoldMs != undefined)
            {
                config.minKeyHoldMs = Number(json.minKeyHoldMs);
            }
            if (json.gameKeyProvider != undefined)
            {
                config.gameKeyProvider = String(json.gameKeyProvider);
            }
            if (json.gameKeyClass != undefined)
            {
                config.gameKeyClass = String(json.gameKeyClass);
            }
            if (json.gameKeyPlayer != undefined)
            {
                config.gameKeyPlayer = int(json.gameKeyPlayer);
            }
            // Backwards-compatible boolean alias for the first integration.
            if (json.followGameCustomKeys == true && config.gameKeyProvider == "")
            {
                config.gameKeyProvider = "nitrome";
            }
            if (json.stickThreshold != undefined)
            {
                config.stickThreshold = Number(json.stickThreshold);
            }
            if (json.padStickThreshold != undefined)
            {
                config.padStickThreshold = Number(json.padStickThreshold);
            }
            if (json.cardinalOnlyDiagonals != undefined)
            {
                config.cardinalOnlyDiagonals = Boolean(json.cardinalOnlyDiagonals);
            }
            if (json.repeat != undefined)
            {
                if (json.repeat.initialDelayMs != undefined)
                {
                    config.repeatInitialDelayMs = Number(json.repeat.initialDelayMs);
                }
                if (json.repeat.intervalMs != undefined)
                {
                    config.repeatIntervalMs = Number(json.repeat.intervalMs);
                }
            }

            var mapping:Object = json.mapping;
            if (mapping != null)
            {
                // A mapping given in the file REPLACES the built-in defaults
                // rather than merging over them: otherwise a user could never
                // remove an action, and an old key would keep firing alongside
                // the new one.
                config.replaceMapping(mapping);
            }
            return config;
        }

        /** Drop the built-in defaults and use `mapping` as the whole table. */
        public function replaceMapping(mapping:Object):void
        {
            keys = {};
            keyLists = {};
            repeats = {};
            names = {};
            applyMapping(mapping);
        }

        /** Merge a mapping table over whatever is already configured. */
        public function applyMapping(mapping:Object):void
        {
            for (var action:String in mapping)
            {
                var entry:* = mapping[action];
                var repeat:Boolean = false;
                var codes:Array = [];
                var labels:Array = [];
                var single:* = entry;
                var list:* = null;

                if (entry is Object && entry.keys != undefined)
                {
                    list = entry.keys;
                    repeat = Boolean(entry.repeat);
                }
                else if (entry is Object && entry.key != undefined)
                {
                    single = entry.key;
                    repeat = Boolean(entry.repeat);
                }

                if (list is Array)
                {
                    for (var i:int = 0; i < list.length; i++)
                    {
                        var listedCode:int = EKey.resolve(list[i]);
                        if (listedCode < 0)
                        {
                            trace("[gamepad] IGNORING unknown key \"" + list[i] + "\" for action \"" + action + "\"");
                            continue;
                        }
                        codes.push(listedCode);
                        labels.push(String(list[i]));
                    }
                }
                else
                {
                    var code:int = EKey.resolve(single);
                    if (code < 0)
                    {
                        // Loud on purpose: silently binding a typo to key code 0
                        // (int(NaN) is 0 in AS3) would look like the pad "sort of"
                        // working while pressing a key nobody asked for.
                        trace("[gamepad] IGNORING unknown key \"" + single + "\" for action \"" + action + "\"");
                        continue;
                    }
                    codes.push(code);
                    labels.push(String(single));
                }

                if (codes.length == 0)
                {
                    continue;
                }
                keyLists[action] = codes;
                keys[action] = int(codes[0]);
                repeats[action] = repeat;
                names[action] = labels.join("+");
            }
        }

        public function keyCode(action:String):int
        {
            var list:Array = keyCodes(action);
            return list.length == 0 ? -1 : int(list[0]);
        }

        /** Every key code an action should hold down (legacy single-key aware). */
        public function keyCodes(action:String):Array
        {
            var list:Array = keyLists[action] as Array;
            if (list != null)
            {
                return list;
            }
            var code:* = keys[action];
            if (code == undefined)
            {
                return [];
            }
            return [int(code)];
        }

        /** Replace an action's key codes without touching other settings. */
        public function overrideKeyCodes(action:String, codes:Array):void
        {
            if (codes == null || codes.length == 0)
            {
                return;
            }
            var copy:Array = [];
            var labels:Array = [];
            for (var i:int = 0; i < codes.length; i++)
            {
                var code:int = int(codes[i]);
                if (code > 0)
                {
                    copy.push(code);
                    labels.push(EKey.describe(code));
                }
            }
            if (copy.length == 0)
            {
                return;
            }
            keyLists[action] = copy;
            keys[action] = int(copy[0]);
            names[action] = labels.join("+");
        }

        public function shouldRepeat(action:String):Boolean
        {
            return repeats[action] == true;
        }

        public function describe(action:String):String
        {
            var code:int = keyCode(action);
            if (code < 0)
            {
                return "-";
            }
            var name:String = names[action] != undefined ? String(names[action]) : EKey.describe(code);
            return name + "(" + code + ")";
        }

        /** Actions worth showing on the overlay, in a stable order. */
        public static const DIAG_ACTIONS:Array = [
            "left", "right", "up", "down", "attack", "skill1", "skill2", "skill3"
        ];
    }
}
