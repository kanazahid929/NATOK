
const fs = require("fs");
const path = require("path");
const axios = require("axios");

module.exports = {
  config: {
    name: "li",
    aliases: ["listgroup", "lgroups", "lg"],
    version: "7.0",
    author: "Prince",
    countDown: 5,
    role: 2,
    shortDescription: "List bot active groups",
    longDescription: "List groups and leave or add by reply",
    category: "owner",
    guide: "{p}li"
  },

  onStart: async function ({ api, event }) {
    return this.showList(api, event);
  },

  showList: async function (api, event) {
    try {
      const threadList = await api.getThreadList(100, null, ["INBOX"]);
      const groups = threadList.filter(t => t.isGroup);

      const activeGroups = [];

      for (const g of groups) {
        try {
          const info = await api.getThreadInfo(g.threadID);

          if (
            info.participantIDs &&
            info.participantIDs.includes(api.getCurrentUserID())
          ) {
            activeGroups.push({
              name: info.threadName || "No Name",
              threadID: g.threadID,
              members: info.participantIDs.length
            });
          }
        } catch (e) {}
      }

      if (!activeGroups.length) {
        return api.sendMessage(
          "❌ Bot is not in any group.",
          event.threadID
        );
      }

      let msg = "📋 BOT ACTIVE GROUPS\n\n";

      activeGroups.forEach((g, i) => {
        msg += `${i + 1}. ${g.name}\n`;
        msg += `🆔 TID: ${g.threadID}\n`;
        msg += `👥 Members: ${g.members}\n\n`;
      });

      msg +=
        "━━━━━━━━━━━━━━\n" +
        "👉 REPLY OPTIONS\n\n" +
        "• 1,2 = Leave groups\n" +
        "• 1 add = Add yourself\n\n" +
        "━━━━━━━━━━━━━━";

      const imageUrl =
        "https://drive.google.com/uc?export=download&id=1KodTWUtGPKtbJzqE8P33HGHM-XORadzQ";

      const imagePath = path.join(__dirname, "li_temp_image.jpg");

      let attachment = null;

      try {
        const response = await axios.get(imageUrl, {
          responseType: "arraybuffer",
          timeout: 15000
        });

        if (
          response.headers["content-type"] &&
          response.headers["content-type"].includes("image")
        ) {
          fs.writeFileSync(imagePath, response.data);
          attachment = fs.createReadStream(imagePath);
        }
      } catch (e) {
        console.log("[LI IMAGE ERROR]", e.message);
      }

      const sendData = attachment
        ? { body: msg, attachment }
        : msg;

      api.sendMessage(sendData, event.threadID, (err, info) => {
        if (err || !info) {
          if (fs.existsSync(imagePath)) {
            fs.unlinkSync(imagePath);
          }
          return;
        }

        global.GoatBot.onReply.set(info.messageID, {
          commandName: "li",
          author: event.senderID,
          groups: activeGroups
        });

        if (fs.existsSync(imagePath)) {
          setTimeout(() => {
            try {
              if (fs.existsSync(imagePath)) {
                fs.unlinkSync(imagePath);
              }
            } catch (e) {}
          }, 15000);
        }
      });

    } catch (error) {
      console.error("[LI ERROR]", error);
      return api.sendMessage(
        "❌ Failed to load group list.",
        event.threadID
      );
    }
  },

  onReply: async function ({ api, event, Reply }) {
    if (event.senderID !== Reply.author) {
      return;
    }

    const text = (event.body || "").trim().toLowerCase();

    if (text.includes("add")) {
      const index = parseInt(text.replace("add", "").trim()) - 1;

      if (
        isNaN(index) ||
        index < 0 ||
        index >= Reply.groups.length
      ) return;

      const g = Reply.groups[index];

      try {
        await api.addUserToGroup(
          event.senderID,
          g.threadID
        );

        return api.sendMessage(
          `✅ Add request sent to: ${g.name}`,
          event.threadID
        );
      } catch (error) {
        return;
      }
    }

    const indexes = text
      .split(/[, ]+/)
      .map(n => parseInt(n) - 1)
      .filter(n => Number.isInteger(n));

    if (!indexes.length) return;

    const uniqueIndexes = [...new Set(indexes)];
    const result = [];

    for (const i of uniqueIndexes) {
      if (i < 0 || i >= Reply.groups.length) continue;

      const g = Reply.groups[i];

      try {
        await api.removeUserFromGroup(
          api.getCurrentUserID(),
          g.threadID
        );

        result.push(`✅ Left: ${g.name}`);
      } catch (error) {}
    }

    if (result.length) {
      return api.sendMessage(
        result.join("\n"),
        event.threadID
      );
    }
  },

  onChat: async function ({ api, event }) {
    if (!event.body) return;

    const text = event.body.trim().toLowerCase();

    if (text === "li") {
      return this.showList(api, event);
    }
  }
};
