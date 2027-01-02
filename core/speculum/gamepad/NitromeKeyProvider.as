package speculum.gamepad
{
    import flash.utils.getDefinitionByName;

    /**
     * Generic adapter for Nitrome games exposing
     * ``com.nitrome.game.Key.custom``.
     *
     * Key.custom layout: [up, down, left, right, attack, jump] for player 1,
     * followed by the same six entries for player 2. The adapter reads the
     * live array every tick, so changes made in the game's Change Keys screen
     * are picked up without restarting or recompiling the SWF.
     */
    public class NitromeKeyProvider implements IKeyProvider
    {
        private var className:String;
        private var player:int;
        private var keyClass:* = null;
        private var lastUp:int = -1;
        private var lastDown:int = -1;
        private var lastLeft:int = -1;
        private var lastRight:int = -1;
        private var lastAttack:int = -1;
        private var lastJump:int = -1;

        public function NitromeKeyProvider(
            className:String = "com.nitrome.game.Key",
            player:int = 1
        )
        {
            this.className = className == null || className == ""
                ? "com.nitrome.game.Key"
                : className;
            this.player = player == 2 ? 2 : 1;
        }

        public function sync(config:GamepadConfig):void
        {
            try
            {
                if (keyClass == null)
                {
                    keyClass = getDefinitionByName(className);
                }
                if (keyClass == null)
                {
                    return;
                }
                var custom:* = keyClass["custom"];
                if (!(custom is Array))
                {
                    return;
                }
                var offset:int = player == 2 ? 6 : 0;
                if (custom.length < offset + 6)
                {
                    return;
                }
                var up:int = int(custom[offset + 0]);
                var down:int = int(custom[offset + 1]);
                var left:int = int(custom[offset + 2]);
                var right:int = int(custom[offset + 3]);
                var attack:int = int(custom[offset + 4]);
                var jump:int = int(custom[offset + 5]);
                var attackChanged:Boolean = false;
                var jumpChanged:Boolean = false;
                // Only touch the config when the game's bindings actually
                // changed; sync() runs on every input pump.
                if (up > 0 && up != lastUp)
                {
                    config.overrideKeyCodes("up", [up]);
                    lastUp = up;
                }
                if (down > 0 && down != lastDown)
                {
                    config.overrideKeyCodes("down", [down]);
                    lastDown = down;
                }
                if (left > 0 && left != lastLeft)
                {
                    config.overrideKeyCodes("left", [left]);
                    lastLeft = left;
                }
                if (right > 0 && right != lastRight)
                {
                    config.overrideKeyCodes("right", [right]);
                    lastRight = right;
                }
                if (attack > 0 && attack != lastAttack)
                {
                    config.overrideKeyCodes("attack", [attack]);
                    lastAttack = attack;
                    attackChanged = true;
                }
                if (jump > 0 && jump != lastJump)
                {
                    config.overrideKeyCodes("skill1", [jump]);
                    lastJump = jump;
                    jumpChanged = true;
                }
                if (attack > 0 && jump > 0
                    && (attackChanged || jumpChanged
                        || config.keyCodes("skill2").length == 0))
                {
                    config.overrideKeyCodes("skill2", [attack, jump]);
                }
            }
            catch (error:Error)
            {
                // Key class not loaded yet (or this is a different game).
            }
        }
    }
}
