package speculum.gamepad
{
    /**
     * Just enough of KeyInjector for InputActions to drive, so the dispatch
     * ORDER can be unit tested without a socket, a stage or a game.
     *
     * This exists because ordering is the one property of the pad layer that a
     * status line cannot show and an end to end test cannot reliably pin down:
     * a wrong order still presses the right keys, just as the wrong combo.
     */
    public interface IKeySink
    {
        /** @param repeat emit auto-repeat KEY_DOWNs while held. */
        function set(keyCode:int, down:Boolean, repeat:Boolean = false):void;

        /**
         * Press `keyCode` on behalf of one action. Callers must pair this with
         * relinquish(); the key stays down until the last holder releases it, so
         * two actions sharing a key code cannot cut each other off.
         */
        function acquire(keyCode:int, repeat:Boolean = false):void;

        /** Release one action's hold on `keyCode`. */
        function relinquish(keyCode:int):void;
    }
}
