const resolveConfig = require('./resolve-config');
const axios = require('axios');

/**
 * @typedef {import('./types').Context} Context
 * @typedef {import('./types').Config} Config
 */

/**
 * @param {Config} pluginConfig -.
 * @param {Context} context -.
 * @example
 * success(pluginConfig, context)
 */
const success = (pluginConfig, context) => {

    const config = resolveConfig(pluginConfig, context);
    const { nextRelease, logger } = context;

    const version = nextRelease.name;
    const webhookUrl = config.webhookUrl;
    const notes = nextRelease.notes;
    const url = `https://github.com/wizarrrrr/wizarr/releases/tag/${version}`;

    const parseNotes = (markdownText) => {
        // Erste Markdown-Ueberschrift linear suchen (kein ReDoS-anfaelliges Regex)
        let headerIndex = -1;
        for (let i = 0; i < markdownText.length; i++) {
            if (markdownText[i] !== '#') continue;
            let j = i;
            while (markdownText[j] === '#') j++;
            if (markdownText[j] && /\s/.test(markdownText[j])) { headerIndex = i; break; }
            i = j - 1;
        }
        // Alles vor der ersten Ueberschrift abschneiden (ohne ReDoS-anfaelliges Regex).
        // firstHeader gewinnt (wie frueher das replace auf '##'); sonst der
        // gefundene Index einer einzeiligen '#'-Ueberschrift. Nur EINMAL kuerzen.
        const firstHeader = markdownText.indexOf('##');
        const cut = firstHeader > 0 ? firstHeader : headerIndex;
        markdownText = markdownText.substring(Math.max(cut, 0));
        markdownText = markdownText.replace(/^[ \t]*\r?\n/gm, '');
        markdownText = markdownText.replace(/^(#+)\s*(.*?)\s*$/gm, '*$2*');
        return markdownText;
    }

    // Check if version is a beta release
    const isBeta = version.includes("beta");

    const discordPayload = {
        embeds: [
            {
                title: `🚀 New ${isBeta ? 'Beta' : ''} Release [${version}] 🚀`,
                description: `We are excited to announce the release of **${version}** of our software! This ${isBeta ? 'beta' : ''} release comes with the following changes. 🎉\n\n**What's New in this ${isBeta ? 'Beta' : ''} Release**\n${parseNotes(notes)}\n**How to Get the ${isBeta ? 'Beta' : ''} Release**\nTo access the ${isBeta ? 'beta' : ''} release, simply pull the latest copy of our ${isBeta ? 'Beta' : ''} Docker Image. Your feedback ${isBeta ? 'on the beta' : ''} is crucial to helping us make this release even better, so please don't hesitate to reach out with any comments, questions, or bug reports.\n\n${isBeta ? 'Thank you for being a part of our beta testing community, and we look forward to your feedback to make this release a success! 🙌' : 'Thank you for being a part of our community, and we look forward to your feedback! 🙌'}\n\n${isBeta ? 'Happy testing! 🧪' : 'Happy updating! 🎉'}`,
                url: url,
                color: 16728405,
                author: {
                    name: "Wizarr Github",
                    url: "https://github.com/wizarrrrr/wizarr",
                    icon_url: "https://avatars.githubusercontent.com/u/113373916"
                },
                footer: {
                    text: "Wizarr Team"
                },
                timestamp: new Date().toISOString(),
            }
        ],
        attachments: []
    };

    try {
        axios.post(webhookUrl, discordPayload);
        logger.log("Successfully sent Discord message.")
    } catch (error) {
        logger.error("Error sending Discord message:", error.message);
        throw error;
    }
}

module.exports = { success }
