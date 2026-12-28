-- What the Telegram bot sent, so it can repeat, edit and recognise a message.
CREATE TABLE telegram_messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- The digits of the bot's token: message ids differ from bot to bot.
    bot_id text NOT NULL,
    chat_id bigint NOT NULL,
    message_id bigint NOT NULL,
    decision_id bigint REFERENCES decisions (id),
    publication_id bigint REFERENCES publications (id),
    has_buttons boolean NOT NULL,
    sent_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    -- When the message was edited to show that nothing is left to answer.
    settled_at timestamptz,
    CHECK ((decision_id IS NULL) <> (publication_id IS NULL)),
    UNIQUE (bot_id, chat_id, message_id)
);
