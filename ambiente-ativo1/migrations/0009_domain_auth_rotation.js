migrate((app) => {
    const adminId = $os.getenv("DOMAIN_ADMIN_ID");
    const password = $os.getenv("DOMAIN_ADMIN_PASSWORD");

    if (!adminId || !password) {
        throw new Error("Credenciais ausentes.");
    }

    const users = app.findRecordsByFilter(
        "users", "id != ''", "", 100, 0
    );

    if (users.length !== 2) {
        throw new Error("Quantidade de usuarios inesperada.");
    }

    let admins = 0;

    for (const user of users) {
        if (user.id === adminId) {
            user.setPassword(password);
            admins++;
        } else {
            user.setRandomPassword();
        }

        user.refreshTokenKey();
        app.save(user);
    }

    if (admins !== 1) {
        throw new Error("Administrador nao localizado.");
    }

    const superusers = app.findRecordsByFilter(
        "_superusers", "id != ''", "", 100, 0
    );

    for (const user of superusers) {
        user.setRandomPassword();
        user.refreshTokenKey();
        app.save(user);
    }

    console.log("SENHAS E TOKENS ROTACIONADOS");
});
