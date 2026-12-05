import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const script = readFileSync(new URL("../superadmin/app.js", import.meta.url), "utf8");
function productionFunction(name, next, context) {
  const start = script.indexOf("function " + name + "(");
  const end = script.indexOf(next, start);
  assert.ok(start >= 0 && end > start);
  return vm.runInNewContext(script.slice(start,end) + "\n" + name, context);
}

for (const required of [true, false]) {
  test("tela de segurança confirma a mudança para " + String(!required), async () => {
    let click, dialog, request, signedOut = false;
    const text = (...values) => values;
    const context = {
      data: { settings: required ? {} : {admin_login_totp:false} },
      crypto, small:text, p:text, panel:text, title:text, between:text, tight:text,
      strong:text, badge:text, row:text, password:()=>"senha", otp:()=>"codigo",
      btn(label, fn) { click = fn; return label; },
      modal(heading, fields, submit, confirm) { dialog = {heading,fields,submit,confirm}; },
      api: async (action, body, id) => {
        request = {action,body,id};
        return {required:!required};
      },
      login() { signedOut = true; },
    };
    const render = productionFunction("loginSecurity","function settings(",context);
    const content = render().flat(Infinity);
    assert.ok(content.includes(required ? "Ativado" : "Desativado"));
    assert.ok(content.includes(required ? "Desativar no login" : "Ativar no login"));
    click();
    assert.equal(request,undefined);
    assert.deepEqual([...dialog.fields].slice(-2),["senha","codigo"]);
    const finish = await dialog.confirm({password:"teste",otp:"codigo"});
    assert.equal(request.action,"auth.setLoginPolicy");
    assert.equal(request.body.required,!required);
    assert.equal(request.body.otp,"codigo");
    assert.equal(request.body.password,"teste");
    assert.ok(request.id);
    assert.equal(signedOut,false);
    finish();
    assert.equal(signedOut,true);
    context.api = async () => ({required});
    await assert.rejects(dialog.confirm({password:"teste",otp:"codigo"}));
  });
}

for (const mode of ["ativado","desativado","indisponível"]) {
  test("formulário de entrada com autenticador " + mode, async () => {
    const input = {required:true,disabled:false};
    let visible = true;
    const code = {querySelector:()=>input, remove(){visible=false;}};
    const form = {insertBefore(){visible=true;}};
    const stub = () => ({});
    let submit, request, entered = false;
    const context = {
      crypto, rev:0, data:null, me:null, currentSession:null, orderView:null,
      root:{replaceChildren(){}}, document:{querySelectorAll:()=>[]}, otp:()=>code,
      feedback:stub, h:tag=>tag==="form"?form:{}, input:stub, password:stub, icon:stub,
      box:stub, panel:stub, between:stub, brand:stub, theme:stub, p:stub,
      formRun(f,m,callback){submit=callback;}, shell(){entered=true;},
      async api(action,body){
        if (action==="auth.loginPolicy") {
          if(mode==="indisponível") throw Error("indisponível");
          return {required:mode==="ativado"};
        }
        request={action,body};
        return {username:"teste"};
      }
    };
    productionFunction("login","const routes=",context)();
    await new Promise(done=>setImmediate(done));
    assert.equal(visible,mode!=="desativado");
    assert.equal(input.required,mode!=="desativado");
    if(mode==="desativado"){
      await submit({username:"teste",password:"senha"});
      assert.equal(request.action,"auth.login");
      assert.equal("otp" in request.body,false);
      assert.equal(entered,true);
    }
  });
}
