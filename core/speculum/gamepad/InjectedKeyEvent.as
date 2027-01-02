package speculum.gamepad
{
    import flash.events.KeyboardEvent;

    /**
     * A KeyboardEvent subclass that can carry a forged key code.
     *
     * KeyboardEvent is sealed AND its keyCode is a read-only getter, so neither
     * `event.keyCode = 65` nor Object.defineProperty works on it. Flash Player's
     * AVM2 exposes no ES5 defineProperty at all (verified on WIN 32,0,0,465), so
     * the standard "shadow the getter" trick is unavailable.
     *
     * `dynamic` is the way through: a dynamic class accepts arbitrary properties
     * at runtime, and an own property takes precedence over an inherited getter
     * during lookup. The game only ever reads `event.keyCode`, and ActionScript
     * parameter types are erased at runtime, so a subclass instance is accepted
     * by `addEventListener(KeyboardEvent.KEY_DOWN, ...)` and reads back the value
     * we assigned.
     */
    public dynamic class InjectedKeyEvent extends KeyboardEvent
    {
        public function InjectedKeyEvent(type:String)
        {
            super(type, true, false, 0, 0);
        }

        /** Assigns the forged key code. Returns false if the runtime refuses. */
        public function forge(keyCode:int):Boolean
        {
            try
            {
                this["keyCode"] = keyCode;
            }
            catch (error:Error)
            {
                return false;
            }
            return this["keyCode"] == keyCode;
        }
    }
}
