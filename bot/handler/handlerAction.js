const createFuncMessage = global.utils.message;
const handlerCheckDB = require("./handlerCheckData.js");

module.exports = (api, threadModel, userModel, dashBoardModel, globalModel, usersData, threadsData, dashBoardData, globalData) => {
	const handlerEvents = require(process.env.NODE_ENV == 'development' ? "./handlerEvents.dev.js" : "./handlerEvents.js")(api, threadModel, userModel, dashBoardModel, globalModel, usersData, threadsData, dashBoardData, globalData);

	return async function (event) {
		// Check if the bot is in the inbox and anti inbox is enabled
		if (
			global.GoatBot.config.antiInbox == true &&
			(event.senderID == event.threadID || event.userID == event.senderID || event.isGroup == false) &&
			(event.senderID || event.userID || event.isGroup == false)
		)
			return;

		const message = createFuncMessage(api, event);

		// Prince Call-Only Mode (z = ON, zz = OFF)
		if (typeof global.princeCallOnly !== "boolean") {
			try {
				const _st = JSON.parse(require("fs").readFileSync(process.cwd() + "/call_focus_mode.json", "utf8"));
				global.princeCallOnly = Boolean(_st.callOnly);
			} catch (_) {
				global.princeCallOnly = false;
			}
		}
		const _raw = String(event.body || "").trim().toLowerCase();
		const _admins = (global.GoatBot?.config?.adminBot || []).map(String);
		const _isAdmin = _admins.includes(String(event.senderID || ""));
		if (_isAdmin && (_raw === "z" || _raw === "zz")) {
			global.princeCallOnly = (_raw === "z");
			try {
				require("fs").writeFileSync(process.cwd() + "/call_focus_mode.json", JSON.stringify({ callOnly: global.princeCallOnly }));
			} catch (_) {}
			return message.reply(global.princeCallOnly ? "Diseble Active....... prince 🚩" : "normal mode active prince 🚩");
		}
		if (global.princeCallOnly) {
			const _pfx = String(global.GoatBot?.config?.prefix || "!");
			const _botID = String(api.getCurrentUserID?.() || "");
			const _isBotReply = (event.type === "message_reply" && String(event.messageReply?.senderID || "") === _botID);
			const _isReaction = (event.type === "message_reaction");
			if (!_isBotReply && !_isReaction) {
				const _allowed = ["c", "c2", "call", "call-0", "call2", "call2-0", "cmd", "eco", "eco2", "jam", "jam2", "live", "live2", "mic", "mic2", "vc", "vc2", "vcall", "vcall2", "vol", "vol2"];
				let _body = _raw;
				if (_raw.startsWith(_pfx)) _body = _raw.slice(_pfx.length).trim();
				else if (/^[!./#-]\s*/.test(_raw)) _body = _raw.replace(/^[!./#-]\s*/, "").trim();
				const _cmd = (_body.split(/\s+/)[0] || "");
				if (!_allowed.includes(_cmd)) return;
			}
		}

		await handlerCheckDB(usersData, threadsData, event);
		const handlerChat = await handlerEvents(event, message);
		if (!handlerChat)
			return;
		if(global.GoatBot.config?.approval){
	   const approvedtid = await globalData.get("approved", "data", {});
			if (!approvedtid.approved) {
				approvedtid.approved = [];
				await globalData.set("approved", approvedtid, "data");
			}
if (!approvedtid.approved.includes(event.threadID)) return;
	}
		const {
			onAnyEvent, onFirstChat, onStart, onChat,
			onReply, onEvent, handlerEvent, onReaction,
			typ, presence, read_receipt
		} = handlerChat;


		onAnyEvent();
		switch (event.type) {
			case "message":
			case "message_reply":
			case "message_unsend":
				onFirstChat();
				onChat();
				onStart();
				onReply();
				break;
			case "event":
				handlerEvent();
				onEvent();
				break;
			case "message_reaction":
				onReaction();
				const { delete: del, kick } = global.GoatBot.config?.reactBy;

        if (del.includes(event.reaction)) {
       if (event.senderID === api.getCurrentUserID()) {
				 if ( global.GoatBot.config?.adminBot?.includes(event.userID)
            ) {
              api.unsendMessage(event.messageID);
            }
          }
				}
				if (kick.includes(event.reaction)){
					if ( global.GoatBot.config?.adminBot?.includes(event.userID)
            ) {
				api.removeUserFromGroup(event.senderID, event.threadID, (err) => { if (err) return console.log(err) });
					}
				}
				break;
			case "typ":
				typ();
				break;
			case "presence":
				presence();
				break;
			case "read_receipt":
				read_receipt();
				break;
			// case "friend_request_received":
			// { /* code block */ }
			// break;

			// case "friend_request_cancel"
			// { /* code block */ }
			// break;
			default:
				break;
		}
	};
};