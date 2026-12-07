const { getTime } = global.utils;
const axios = require("axios");
const fs = require("fs");
const path = require("path");

if (!global.temp.welcomeEvent)
    global.temp.welcomeEvent = {};

// 🔥 ALWAYS DOWNLOAD LATEST VIDEO
async function downloadLatestVideo(url, videoPath) {
    const tempPath = videoPath + ".tmp";

    try {
        const response = await axios.get(url, {
            responseType: "arraybuffer",
            timeout: 120000,
            maxRedirects: 10,
            maxContentLength: Infinity
        });

        const buffer = Buffer.from(response.data);

        // MP4 file validation
        if (
            buffer.length < 12 ||
            buffer.toString("ascii", 4, 8) !== "ftyp"
        ) {
            throw new Error("Invalid MP4 file received from Google Drive");
        }

        // Save new video first
        fs.writeFileSync(tempPath, buffer);

        // Replace old video
        fs.renameSync(tempPath, videoPath);

        return videoPath;

    } catch (err) {
        if (fs.existsSync(tempPath))
            fs.unlinkSync(tempPath);

        throw err;
    }
}

module.exports = {
    config: {
        name: "welcome",
        version: "3.3",
        author: "MD SIYAM OFFICIAL",
        category: "events"
    },

    langs: {
        en: {
            session1: "morning",
            session2: "noon",
            session3: "afternoon",
            session4: "evening",

            welcomeMessage: "‎𝘽𝙊𝙏 𝘾𝙊𝙉𝙉𝙀𝘾𝙏𝙀𝘿 𝙎𝙐𝘾𝘾𝙀𝙎𝙎𝙁𝙐𝙇𝙇🏴‍☠️📌\n\n𝗟𝗢𝗔𝗗𝗜𝗡𝗚 . . . ...👾🔥😈 /// 𝗔͟𝗖͟͠𝗧𝗜͟͠𝗩𝗘𝗗📨💀⚡▓▓▓▓▓░░░░░ 99% .......\n  ╭────────────◊\n\n🧸—͟͞͞★চলে এসেছি ⚡🧸\n তোমাদের মাঝে 👀📌🕸️\nকেমন আছো প্রিয় 🏴‍☠️☄️\n\n—͟͞͞★—͟͞͞★𝑩𝑫 𝑨𝑻𝑻𝑨𝑪𝑲 𝑪𝒀𝑩𝑬𝑹 𝑨𝑹𝑴𝒀—͟͞͞★যেকোনো- প্রয়োজনে আমার 𝐏𝐑𝐈𝐍𝐂𝐄 ভাইকে নক দিতে পারেন ধন্যবাদ ❤️‍🩹 ⚡ ⚠️\n\n\n📌👀𝗳𝗮𝗰𝗲𝗯𝗼𝗼𝗸..... https://www.facebook.com/profile.php?id=61596235810120\n\n 𝐂𝐄𝐎⸙𝙋𝙍𝙄𝙉𝘾𝙀- 007 🕸️\n╰─────────◊",

            defaultWelcomeMessage: `🫧🫧👀 প্রিয় মেম্বার 🫵💗🥰
╭•┄┅════❁🌺❁════┅┄•╮ 
{userName}

╰•┄┅════❁🌺❁════┅┄•╯
আসসালামু আলাইকুম 💚👑

আপনাকে স্বাগতম 🏴‍☠️☄️
আমাদের.. {boxName} 💥 এর পক্ষ থেকে..! 🤗🫰

👑আসা করি আপনার মূল্যবান..!\nসময় টুকু দিয়ে আমাদের পাশে থাকবেন এবং বক্সের নিয়ম কানুন\n মেনে চলবেন ও বক্সের সবার সাথে \nসুন্দর করে কথা বলবেন....!🤗\n এবং খেয়াল রাখবেন আপনার কথায় \nযেনো কেও কষ্ট না পায়...!☺️🥰 \n💥⚡🚩🫰


𝘽𝙊𝙏 𝘾𝙍𝙀𝘼𝙏𝙊𝙍 : 𝘾𝙀𝙊⚡🚩 𝙋𝙍𝙄𝙉𝘾𝙀 👀⚠️👑`
        }
    },

    onStart: async ({ threadsData, message, event, api, getLang }) => {
        if (event.logMessageType !== "log:subscribe") return;

        return async function () {
            const { threadID } = event;
            const added = event.logMessageData.addedParticipants;

            // 🔥 BOT ADD
            if (added.some(p => p.userFbId == api.getCurrentUserID())) {

                api.changeNickname(
                    "⎯͢➤⃚͜͡➺𝗳ɑ͜͡𝗸𝗲 𝘀𝗺𝗶𝗹𝗶𝗻͜͡𝗴⎯͢✨🩷🪽",
                    threadID,
                    api.getCurrentUserID()
                );

                const botAddVideo = "https://drive.google.com/uc?export=download&id=1fSZ5kf13N7Xks3fI-7zLJb2Q_z9XWI1W";
                const videoPath = path.join(__dirname, "bot_add.mp4");

                try {
                    await downloadLatestVideo(botAddVideo, videoPath);

                    return await message.send({
                        body: getLang("welcomeMessage"),
                        attachment: fs.createReadStream(videoPath)
                    });

                } catch (err) {
                    console.error("[WELCOME BOT VIDEO ERROR]", err.message);

                    return message.send({
                        body: getLang("welcomeMessage")
                    });
                }
            }

            // 🔥 MEMBER ADD
            if (!global.temp.welcomeEvent[threadID]) {
                global.temp.welcomeEvent[threadID] = {
                    joinTimeout: null,
                    dataAddedParticipants: []
                };
            }

            global.temp.welcomeEvent[threadID].dataAddedParticipants.push(...added);

            clearTimeout(global.temp.welcomeEvent[threadID].joinTimeout);

            global.temp.welcomeEvent[threadID].joinTimeout = setTimeout(async () => {
                const welcomeData = global.temp.welcomeEvent[threadID];

                try {
                    const threadInfo = await threadsData.get(threadID);

                    if (threadInfo.settings.sendWelcomeMessage === false)
                        return;

                    const newUsers = welcomeData.dataAddedParticipants;

                    const names = [];
                    const mentions = [];

                    for (const u of newUsers) {
                        names.push(u.fullName);
                        mentions.push({
                            tag: u.fullName,
                            id: u.userFbId
                        });
                    }

                    if (names.length === 0) return;

                    let welcomeMsg = threadInfo.data.welcomeMessage || getLang("defaultWelcomeMessage");

                    const multi = names.length > 1;

                    welcomeMsg = welcomeMsg
                        .replace(/\{userName\}/g, names.join(", "))
                        .replace(/\{boxName\}|\{threadName\}/g, threadInfo.threadName)
                        .replace(/\{multiple\}/g, multi ? "আপনারা" : "আপনি");

                    // 🔥 MEMBER VIDEO - ALWAYS GET LATEST VERSION
                    const memberVideo = "https://drive.google.com/uc?export=download&id=1esGImed_yL8QEt5jszDNBYlIwA1wX9iC";

                    const videoPath = path.join(__dirname, "member_add.mp4");

                    try {
                        await downloadLatestVideo(memberVideo, videoPath);

                        await message.send({
                            body: welcomeMsg,
                            attachment: fs.createReadStream(videoPath),
                            mentions
                        });

                    } catch (err) {
                        console.error("[WELCOME MEMBER VIDEO ERROR]", err.message);

                        await message.send({
                            body: welcomeMsg,
                            mentions
                        });
                    }

                } catch (err) {
                    console.error("[WELCOME EVENT ERROR]", err);
                } finally {
                    delete global.temp.welcomeEvent[threadID];
                }

            }, 1500);
        };
    }
};
