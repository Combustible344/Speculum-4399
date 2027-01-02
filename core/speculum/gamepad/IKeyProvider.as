package speculum.gamepad
{
    /**
     * Synchronises a game's own key-binding table into the pad key map.
     *
     * Implementations are game-engine adapters, not game-specific injection
     * code: GamepadBridge only knows this interface and never references any
     * game class directly.
     */
    public interface IKeyProvider
    {
        function sync(config:GamepadConfig):void;
    }
}
