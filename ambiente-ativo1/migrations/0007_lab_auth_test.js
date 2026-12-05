migrate((app) => {
    const adminEmail = $os.getenv("LAB_ADMIN_EMAIL");
    const adminPassword = $os.getenv("LAB_ADMIN_PASSWORD");
    const testEmail = $os.getenv("LAB_TEST_EMAIL");
    const testPassword = $os.getenv("LAB_TEST_PASSWORD");

    if (!adminEmail || !adminPassword ||
        !testEmail || !testPassword) {
        throw new Error("Credenciais de teste ausentes.");
    }

    const admin = app.findAuthRecordByEmail(
        "users", adminEmail
    );

    admin.setPassword(adminPassword);
    admin.refreshTokenKey();

    app.save(admin);

    const collection =
        app.findCollectionByNameOrId("users");

    const testUser = new Record(collection);

    testUser.setEmail(testEmail);
    testUser.setPassword(testPassword);
    testUser.setVerified(true);
    testUser.set("name", "Usuario de teste");

    app.save(testUser);

    // Inutiliza as senhas anteriores dos superusuarios
    // exclusivamente nesta copia de laboratorio.

    const superusers = app.findRecordsByFilter(
        "_superusers", "id != ''", "", 100, 0
    );

    for (const user of superusers) {
        user.setRandomPassword();
        user.refreshTokenKey();
        app.save(user);
    }

    console.log("CREDENCIAIS DE LABORATORIO ATUALIZADAS");
});
