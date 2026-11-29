module.exports = {
    config: {
        name: "sstime",
        version: "2.0",
        author: "acs prince vai",
        countDown: 5,
        role: 0,
        description: {
            en: "princeNotice"
        },
        category: "group",
        guide: {
            en: "princeGuide"
        }
    },

    onStart: async function ({ message, event, api }) {
        const princeThreadID = event.threadID;

        try {
            const princeThreadInfo = await api.getThreadInfo(princeThreadID);
            const princeParticipantIDs = princeThreadInfo.participantIDs;

            if (!princeParticipantIDs || princeParticipantIDs.length === 0) {
                return message.reply("princeError");
            }

            const princeBotID = api.getCurrentUserID();
            const princeMembersToMention = princeParticipantIDs.filter(princeID => princeID !== princeBotID);

            let princeBaseText = 
`📢 HELLO EVERYONE! 👋

━━━━━━━━━━━━━━━━━━━━
🔥 SS TIME STARTING NOW 🔥
━━━━━━━━━━━━━━━━━━━━
আসসালামু আলাইকুম! ❤

⚠ সকল মেম্বারদের দৃষ্টি আকর্ষণ করছি!

🕘 SS টাইম শুরু হয়েছে।
সবাই তাড়াতাড়ি কলে চলে আসেন। 📞
সপ্তাহে ২ দিন সস টাইম রাখা হয়েছে..! তারপর ও যদি কেউ সস টাইম এ না আসে,, তাহলে তাদের কিন্তু কিক মেরে দেওয়া হবে....!:)😡😡
তাই সবাই সময়মতো কলে চলে আসেন। ❤

━━━━━━━━━━━━━━━━━━━━
👑 আদেশক্রমে....!
━━━━━━━━━━━━━━━━━━━━
💠 L-CEO = মিষ্টি পাখী 
💠 PORICHALOK = আদিল
💠 প্রতিষ্ঠাতা = অনিক
💠 CEO SIR = শুভ্র চৌধুরী

❥𝄞𝙋𝙡𝙖̷𝙩𝙤̷𝙣𝙞̷𝙘💖𝙇𝙤̷𝙫𝙚💖𝘼𝙙̷𝙙𝙖💖𝘽𝙤̷𝙭𝄞❥

`;

            let princeBody = princeBaseText;
            let princeMentions = [];

            for (const princeUserID of princeMembersToMention) {
                let princeName = "princeMember";
                try {
                    const princeUserInfo = await api.getUserInfo(princeUserID);
                    princeName = princeUserInfo[princeUserID]?.name || "princeMember";
                } catch (princeErr) {
                    princeName = "princeMember";
                }

                const princeTagString = `@${princeName} `;
                const princeFromIndex = princeBody.length;
                princeBody += princeTagString;

                princeMentions.push({
                    tag: princeTagString.trim(),
                    id: princeUserID,
                    fromIndex: princeFromIndex
                });
            }

            await api.sendMessage({
                body: princeBody,
                mentions: princeMentions
            }, princeThreadID);

        } catch (princeMainErr) {
            console.error(princeMainErr);
            return message.reply("princeFailed");
        }
    }
};
