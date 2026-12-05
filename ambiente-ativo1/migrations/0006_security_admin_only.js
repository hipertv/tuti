migrate((app) => {
    const users = app.findRecordsByFilter(
        "users", "id != ''", "", 2, 0
    );

    if (users.length !== 1) {
        throw new Error(
            "Esperado exatamente um usuario inicial."
        );
    }

    const adminId = users[0].id;

    if (!/^[a-zA-Z0-9]+$/.test(adminId)) {
        throw new Error("ID administrativo invalido.");
    }

    const adminRule =
        '@request.auth.id = "' + adminId + '"';

    const collections = [
        "agent_conversations",
        "agent_messages",
        "ai_settings",
        "audit_logs",
        "clients",
        "contacts",
        "crm_leads",
        "expenses",
        "invoices",
        "lead_interactions",
        "payments",
        "plans",
        "resellers",
        "sdr_logs",
        "servers",
        "settings"
    ];

    for (const name of collections) {
        const col = app.findCollectionByNameOrId(name);

        col.listRule = adminRule;
        col.viewRule = adminRule;
        col.createRule = adminRule;
        col.updateRule = adminRule;
        col.deleteRule = adminRule;

        if (name === "audit_logs") {
            col.updateRule = null;
            col.deleteRule = null;
        }

        app.save(col);
    }

    const userCollection =
        app.findCollectionByNameOrId("users");

    userCollection.createRule = null;
    userCollection.listRule =
        adminRule + " && id = @request.auth.id";
    userCollection.viewRule =
        adminRule + " && id = @request.auth.id";
    userCollection.updateRule = null;
    userCollection.deleteRule = null;
    userCollection.manageRule = null;

    app.save(userCollection);

    const agents =
        app.findCollectionByNameOrId("local_ai_agents");

    agents.listRule = null;
    agents.viewRule = null;
    agents.createRule = null;
    agents.updateRule = null;
    agents.deleteRule = null;

    app.save(agents);

    console.log(
        "PROTECAO ADMINISTRATIVA APLICADA"
    );
});
