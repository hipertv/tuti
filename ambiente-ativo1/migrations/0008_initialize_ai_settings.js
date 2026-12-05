migrate((app) => {
    const records = app.findRecordsByFilter(
        "ai_settings", "id != ''", "", 2, 0
    );

    if (records.length > 1) {
        throw new Error(
            "Configuracoes de IA duplicadas."
        );
    }

    if (records.length === 0) {
        const collection =
            app.findCollectionByNameOrId("ai_settings");

        const record = new Record(collection);

        record.set("llm_provider", "OPENAI");
        record.set("audio_reply_enabled", false);

        app.save(record);
    }

    console.log(
        "CONFIGURACAO INICIAL DE IA PREPARADA"
    );
});
