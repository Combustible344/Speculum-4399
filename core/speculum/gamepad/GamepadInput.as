package speculum.gamepad
{
    import flash.utils.ByteArray;

    /**
     * Decodes the 14-byte frames produced by speculum/bridge_server.py and
     * normalises them into a single "buttons + axes" snapshot.
     *
     * Frame: 0x47 | seq u8 | buttons u16le | lx i16le | ly i16le | rx i16le |
     *        ry i16le | lt u8 | rt u8
     *
     * Everything read from a socket is untrusted: the magic byte is used to
     * resynchronise, and frames with a bogus button mask are dropped.
     */
    public class GamepadInput
    {
        public static const FRAME_SIZE:int = 14;
        private static const MAGIC:int = 0x47; // 'G'

        public var buttons:int = 0;
        public var lx:Number = 0;
        public var ly:Number = 0;
        public var rx:Number = 0;
        public var ry:Number = 0;
        public var lt:int = 0;
        public var rt:int = 0;
        public var seq:int = 0;
        public var frameCount:int = 0;

        /** Leftover bytes of a split frame, kept between socket reads. */
        private var pending:ByteArray = new ByteArray();

        public function GamepadInput()
        {
        }

        public function get dpadUp():Boolean
        {
            return (buttons & 0x0001) != 0;
        }

        public function get dpadDown():Boolean
        {
            return (buttons & 0x0002) != 0;
        }

        public function get dpadLeft():Boolean
        {
            return (buttons & 0x0004) != 0;
        }

        public function get dpadRight():Boolean
        {
            return (buttons & 0x0008) != 0;
        }

        public function get start():Boolean
        {
            return (buttons & 0x0010) != 0;
        }

        public function get back():Boolean
        {
            return (buttons & 0x0020) != 0;
        }

        public function get lthumb():Boolean
        {
            return (buttons & 0x0040) != 0;
        }

        public function get rthumb():Boolean
        {
            return (buttons & 0x0080) != 0;
        }

        public function get lb():Boolean
        {
            return (buttons & 0x0100) != 0;
        }

        public function get rb():Boolean
        {
            return (buttons & 0x0200) != 0;
        }

        public function get a():Boolean
        {
            return (buttons & 0x0400) != 0;
        }

        public function get b():Boolean
        {
            return (buttons & 0x0800) != 0;
        }

        public function get x():Boolean
        {
            return (buttons & 0x1000) != 0;
        }

        public function get y():Boolean
        {
            return (buttons & 0x2000) != 0;
        }

        /**
         * Consume a freshly read socket chunk. Returns how many complete frames
         * were folded into the current state.
         */
        public function feed(bytes:ByteArray, onFrame:Function = null):int
        {
            var consumed:int = 0;
            if (bytes != null && bytes.length > 0)
            {
                append(pending, bytes, 0, bytes.length);
            }

            while (pending.length >= FRAME_SIZE)
            {
                if (pending[0] != MAGIC)
                {
                    // Lost sync (or the bridge is idling with all-zero frames,
                    // which contain no magic at all). Drop forward to the next
                    // header candidate, but ALWAYS keep the trailing
                    // FRAME_SIZE - 1 bytes: a byte that looks like junk now may
                    // be the first byte of a frame that has not fully arrived.
                    // Without this the fresh tail is discarded, the next read
                    // appends it again, and the buffer grows without bound.
                    var next:int = findMagic(pending, 1);
                    if (next < 0)
                    {
                        pending = sliceFrom(pending, pending.length - (FRAME_SIZE - 1));
                        break;
                    }
                    pending = sliceFrom(pending, next);
                    continue;
                }
                var seq:int = readByte(pending, 1);
                var mask:int = readByte(pending, 2) | (readByte(pending, 3) << 8);
                var lxIn:int = readSignedShort(pending, 4);
                var lyIn:int = readSignedShort(pending, 6);
                var rxIn:int = readSignedShort(pending, 8);
                var ryIn:int = readSignedShort(pending, 10);
                var ltIn:int = readByte(pending, 12);
                var rtIn:int = readByte(pending, 13);
                pending = sliceFrom(pending, FRAME_SIZE);

                buttons = mask;
                lx = lxIn;
                ly = lyIn;
                rx = rxIn;
                ry = ryIn;
                lt = ltIn;
                rt = rtIn;
                frameCount++;
                consumed++;
                if (onFrame != null)
                {
                    onFrame();
                }
            }
            return consumed;
        }

        public function reset():void
        {
            pending = new ByteArray();
            buttons = 0;
            lx = 0;
            ly = 0;
            rx = 0;
            ry = 0;
            lt = 0;
            rt = 0;
        }

        public function buttonHex():String
        {
            var hex:String = buttons.toString(16).toUpperCase();
            while (hex.length < 4)
            {
                hex = "0" + hex;
            }
            return "0x" + hex;
        }

        /** Append `length` bytes of `source` (starting at `offset`) to `target`. */
        private function append(target:ByteArray, source:ByteArray, offset:uint, length:uint):void
        {
            var position:uint = source.position;
            source.position = offset;
            target.position = target.length;
            target.writeBytes(source, offset, length);
            source.position = position;
        }

        /** index of the next MAGIC byte at or after `from`, or -1. */
        private function findMagic(buffer:ByteArray, from:int):int
        {
            for (var i:int = from; i < buffer.length; i++)
            {
                if (buffer[i] == MAGIC)
                {
                    return i;
                }
            }
            return -1;
        }

        /** A copy of buffer[from..end]; also used to drain the front. */
        private function sliceFrom(buffer:ByteArray, from:int):ByteArray
        {
            var out:ByteArray = new ByteArray();
            if (from < 0)
            {
                from = 0;
            }
            if (from < buffer.length)
            {
                buffer.position = from;
                buffer.readBytes(out, 0, buffer.length - from);
            }
            return out;
        }

        private function readByte(buffer:ByteArray, index:int):int
        {
            return buffer[index] & 0xFF;
        }

        private function readSignedShort(buffer:ByteArray, index:int):int
        {
            var value:int = (buffer[index] & 0xFF) | ((buffer[index + 1] & 0xFF) << 8);
            return value >= 0x8000 ? value - 0x10000 : value;
        }
    }
}
