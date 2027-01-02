package speculum.loader
{
	import flash.system.LoaderContext;
	import flash.system.ApplicationDomain;
	import flash.system.Security;
	import flash.display.Loader;
	import flash.events.Event;
	import flash.events.UncaughtErrorEvent;
	import flash.display.DisplayObject;
	import flash.events.DataEvent;
	import flash.utils.setTimeout;
	import flash.net.URLLoader;
	import flash.net.URLRequest;
	import unit4399.events.*;
	import speculum.gamepad.GamepadBridge;
	import flash.display.Loader;
	import flash.display.LoaderInfo;
	import flash.display.MovieClip;
	import flash.globalization.DateTimeFormatter;
	import flash.globalization.LocaleID;

	public class SpeculumLoader extends MovieClip
	{
		private var _loaderContext:LoaderContext;
		private var _loader:Loader;
		private var game:* = null;
		private var config:Object = null;
		// Fake 4399 point balance; overridden by game.json "balance" when present.
		private var pointBalance:Number = 20000;
		private var formatter:DateTimeFormatter = new DateTimeFormatter(LocaleID.DEFAULT);
		/** Kept public so the injected pad layer cannot be garbage collected. */
		public var gamepad:GamepadBridge = null;
		/** Uncaught errors seen before GamepadBridge exists; flushed in startGamepad(). */
		private var pendingErrors:Array = [];

		public function SpeculumLoader(params:Object = null):void
		{
			super();
			Security.allowDomain("*");
			Security.allowInsecureDomain("*");
			this.formatter.setDateTimePattern("yyyy-MM-dd HH:mm:ss");
			addEventListener(Event.ADDED_TO_STAGE, this.loadConfig);
		}

		private function loadConfig(e:Event):void
		{
			removeEventListener(Event.ADDED_TO_STAGE, this.loadConfig);
			try
			{
				this.loaderInfo.uncaughtErrorEvents.addEventListener(
					UncaughtErrorEvent.UNCAUGHT_ERROR, this.onUncaughtError
				);
			}
			catch (error:Error)
			{
				trace("[gamepad] could not install main error handler: " + error.message);
			}
			var loader:URLLoader = new URLLoader();
			loader.addEventListener(Event.COMPLETE, this.loadGame);
			loader.load(new URLRequest("game.json"));
		}

		private function loadGame(e:Event):void
		{
			trace("loadGame");
			removeEventListener(Event.COMPLETE, this.loadGame);
			this.config = JSON.parse(e.target.data);
			if (this.config.balance != null)
			{
				var configuredBalance:Number = Number(this.config.balance);
				if (!isNaN(configuredBalance))
				{
					this.pointBalance = configuredBalance;
				}
			}

			var loader:Loader = new Loader();
			try
			{
				// Install before load() so errors thrown while the game SWF
				// initialises its first frame are captured as well.
				loader.contentLoaderInfo.uncaughtErrorEvents.addEventListener(
					UncaughtErrorEvent.UNCAUGHT_ERROR, this.onUncaughtError
				);
			}
			catch (error:Error)
			{
				trace("[gamepad] could not install game error handler: " + error.message);
			}
			loader.contentLoaderInfo.addEventListener(Event.COMPLETE, this.onLoadComplete);
			loader.load(new URLRequest(this.config.gamefile), new LoaderContext(false, ApplicationDomain.currentDomain));
		}

		private function onLoadComplete(e:Event):void
		{
			trace("onLoadComplete");
			removeEventListener(Event.COMPLETE, this.onLoadComplete);
			var loaderInfo:LoaderInfo = LoaderInfo(e.target);
			this.game = loaderInfo.content;
			try
			{
				this.game.setHold(this);
			}
			catch (e:Error)
			{
				trace(e);
			}
			this.addChild(this.game as DisplayObject);
			trace("ok");
			this.startGamepad();
		}

		/**
		 * Capture uncaught errors from either the game SWF or this loader.
		 * We forward them to the diagnostic panel/file instead of letting the
		 * debugger print the same stack every frame, and keep the game loop alive.
		 */
		private function onUncaughtError(event:UncaughtErrorEvent):void
		{
			try
			{
				event.preventDefault();
			}
			catch (ignore:Error)
			{
			}
			var message:String = "";
			var stack:String = "";
			if (event.error is Error)
			{
				var error:Error = event.error as Error;
				message = error.message;
				stack = error.getStackTrace();
			}
			else
			{
				message = String(event.error);
			}
			trace("[gamepad] UNCAUGHT " + message + "\n" + stack);
			if (this.gamepad != null)
			{
				try
				{
					this.gamepad.recordError(message, stack);
				}
				catch (ignore2:Error)
				{
				}
			}
			else
			{
				this.pendingErrors.push({message: message, stack: stack});
			}
		}

		/**
		 * Start the native gamepad layer on the shared stage.
		 *
		 * The layer lives in Main.swf (which we control) rather than in the
		 * injected game SWF, and only dispatches ordinary KeyboardEvents on the
		 * shared stage. Games that listen to KEY_DOWN/KEY_UP or poll their own
		 * key-state table (as Double Edged does in com.nitrome.game.Key) work
		 * without any game-specific patches.
		 */
		private function startGamepad():void
		{
			try
			{
				this.gamepad = new GamepadBridge();
				this.gamepad.attach(stage);
				trace("[speculum] gamepad layer attached");
				for (var i:int = 0; i < this.pendingErrors.length; i++)
				{
					var pending:Object = this.pendingErrors[i];
					try
					{
						this.gamepad.recordError(
							String(pending.message), String(pending.stack)
						);
					}
					catch (ignorePending:Error)
					{
					}
				}
				this.pendingErrors = [];
			}
			catch (error:Error)
			{
				trace("[speculum] gamepad layer failed to start: " + error.message);
			}
		}

		/* API */

		private var logInfo:Object = null;
		public function get isLog():Object
		{
			trace("isLog");
			return this.logInfo;
		}

		public function showLogPanel():void
		{
			trace("showLogPanel");
			var log:Object = {
					uid: 1,
					name: "test"
				};
			this.logInfo = log;
			setTimeout(function():void
				{
					stage.dispatchEvent(new SaveEvent(SaveEvent.LOG, log));
				}, 500);
		}

		public function getServerTime():void
		{
			trace("getServerTime");
			setTimeout(function():void
				{
					stage.dispatchEvent(new DataEvent("serverTimeEvent", false, false, formatter.format(new Date())));
				}, 1000);
		}

		public function getData(ui:Boolean = true, index:Number = 0):void
		{
			trace("getData");
			var request:URLRequest = new URLRequest(config.server + "http://api.speculum.fake/save/get/" + index);
			var loader:URLLoader = new URLLoader();
			loader.addEventListener(Event.COMPLETE, function(e:Event):void
				{
					stage.dispatchEvent(new SaveEvent(SaveEvent.SAVE_GET, JSON.parse(e.target.data).data, true, false));
				});
			loader.load(request);
		}

		public function getList():void
		{
			trace("getList");
			var request:URLRequest = new URLRequest(config.server + "http://api.speculum.fake/save/list");
			var loader:URLLoader = new URLLoader();
			loader.addEventListener(Event.COMPLETE, function(e:Event):void
				{
					stage.dispatchEvent(new SaveEvent(SaveEvent.SAVE_LIST, JSON.parse(e.target.data), true, false));
				});
			loader.load(request);
		}

		public function saveData(title:String, data:Object, ui:Boolean = true, index:int = 0):void
		{
			trace("saveData");

			var request:URLRequest = new URLRequest(config.server + "http://api.speculum.fake/save/save");
			request.method = "POST";
			request.data = JSON.stringify( {
						"index": index,
						"title": title,
						"data": data,
						"datetime": formatter.format(new Date())
					});
			request.contentType = "application/json";
			var loader:URLLoader = new URLLoader();
			loader.addEventListener(Event.COMPLETE, function(e:Event):void
				{
					stage.dispatchEvent(new SaveEvent(SaveEvent.SAVE_SET, true, true, false));
				});
			loader.load(request);
		}

		public function getBalance():void
		{
			trace("getBalance");
			var balance:Number = this.pointBalance;
			setTimeout(function():void
				{
					stage.dispatchEvent(new PayEvent(PayEvent.GET_MONEY, {balance: balance}, true, false));
				}, 500);
		}

		public function decMoney_As3(param1:int):void
		{
			trace("decMoney_As3");
			stage.dispatchEvent(new PayEvent(PayEvent.DEC_MONEY, {balance: this.pointBalance}, true, false));
		}

		public function getVariables(idx:int, ids:Array):void
		{
			trace("getVariables, idx: " + idx + ", ids: " + ids);
			setTimeout(function():void
				{
					stage.dispatchEvent(new UnionEvent(UnionEvent.UNION_ERROR, {
									code: "99999",
									msg: "NOT SUPPORTED"
								}, true, false));
				}, 500);
		}

		public function getStoreState():void
		{
			trace("getStoreState");
			setTimeout(function():void
				{
					stage.dispatchEvent(new DataEvent("StoreStateEvent", false, false, "1"));
				}, 500);
		}

		public function buyPropNd(param1:Object):void
		{
			trace("buyPropNd");
			param1.balance = this.pointBalance;
			setTimeout(function():void
				{
					stage.dispatchEvent(new ShopEvent(ShopEvent.SHOP_BUY_ND, param1, true, false));
				}, 500);
		}

		public function getTotalPaiedFun(exInfo:Object = null):void
		{
			trace("getTotalPaiedFun");
			var totalPaied:Number = this.pointBalance;
			setTimeout(function():void
				{
					stage.dispatchEvent(new PayEvent(PayEvent.PAY_MONEY, {balance: totalPaied}, true, false));
				}, 500);
		}

		public function getTotalRechargedFun(exInfo:Object = null):void
		{
			trace("getTotalRechargedFun");
			var totalRecharged:Number = this.pointBalance;
			setTimeout(function():void
				{
					stage.dispatchEvent(new PayEvent(PayEvent.RECHARGED_MONEY, {balance: totalRecharged}, true, false));
				}, 500);
		}

		public function submitScoreToRankLists(idx:uint, rankInfoAry:Array):void
		{
			trace("submitScoreToRankLists, idx: " + idx + ", rankInfoAry: " + rankInfoAry);
			setTimeout(function():void
				{
					stage.dispatchEvent(new RankListEvent(RankListEvent.RANKLIST_SUCCESS, {
									apiName: "3",
									data: [ {
											code: "1",
											message: "NOT SUPPORTED"
										}]
								}, true, false));
				}, 500);
		}
	}
}
