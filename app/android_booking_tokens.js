// Calls the installed APK's SDKs. No UI interaction and no booking/network API calls.
let client = null;
let application = null;
const siteKey = '6LcP5cIpAAAAAGcPpM16MAl179fEJujaii0U2nok';

function javaCall(fn) {
  return new Promise((resolve, reject) => {
    Java.performNow(() => {
      try { resolve(fn()); } catch (_) { reject(new Error('Android SDK invocation failed')); }
    });
  });
}

function taskResult(task, timeoutMs = 25000) {
  return new Promise((resolve, reject) => {
    const started = Date.now();
    const timer = setInterval(() => {
      Java.performNow(() => {
        try {
          if (!task.isComplete()) {
            if (Date.now() - started > timeoutMs) {
              clearInterval(timer); reject(new Error('Android SDK timed out'));
            }
            return;
          }
          clearInterval(timer);
          if (!task.isSuccessful()) { reject(new Error('Android SDK rejected token request')); return; }
          resolve(Java.retain(task.getResult()));
        } catch (_) { clearInterval(timer); reject(new Error('Android SDK task failed')); }
      });
    }, 100);
  });
}

rpc.exports = {
  async prepare() {
    const meta = await javaCall(() => {
      application = Java.retain(Java.use('android.app.ActivityThread').currentApplication());
      const packageName = application.getPackageName().toString();
      if (packageName !== 'com.vinhomes.resident') throw new Error('Unexpected app');
      return {
        device_id: Java.use('android.provider.Settings$Secure').getString(
          application.getContentResolver(), 'android_id').toString(),
        version: application.getPackageManager().getPackageInfo(packageName, 0).versionName.value.toString()
      };
    });
    if (meta.version !== '1.6.0') throw new Error('SDK bridge supports APK 1.6.0 only');
    const task = await javaCall(() => {
      const sdk = Java.use('com.google.android.recaptcha.Recaptcha');
      return Java.retain(sdk.getTasksClient.overload(
        'android.app.Application', 'java.lang.String', 'long').call(sdk, application, siteKey, 10000));
    });
    const result = await taskResult(task);
    client = await javaCall(() => Java.retain(Java.cast(result,
      Java.use('com.google.android.recaptcha.RecaptchaTasksClient'))));
    return meta;
  },

  async headers() {
    if (client === null) throw new Error('SDK bridge is not prepared');
    let appCheckToken = null;
    // App Check can fail on the same emulator where the official app booked successfully.
    // Preserve that distinction; never invent an attestation token.
    try {
      const task = await javaCall(() => {
        const FirebaseApp = Java.use('com.google.firebase.FirebaseApp');
        const Modifier = Java.use('java.lang.reflect.Modifier');
        let firebase = null;
        for (const method of FirebaseApp.class.getDeclaredMethods()) {
          if (method.getReturnType().getName().toString() === 'com.google.firebase.FirebaseApp' &&
              method.getParameterTypes().length === 0 && Modifier.isStatic(method.getModifiers())) {
            firebase = Java.cast(method.invoke(null, Java.array('java.lang.Object', [])), FirebaseApp);
            break;
          }
        }
        if (firebase === null) throw new Error('No default Firebase app');
        const sdk = Java.use('com.google.firebase.appcheck.FirebaseAppCheck').e(firebase);
        return Java.retain(sdk.d(false)); // Name in this APK after R8 obfuscation.
      });
      const result = await taskResult(task, 10000);
      appCheckToken = await javaCall(() => {
        const base = Java.use('com.google.firebase.appcheck.AppCheckToken').class;
        for (const accessor of base.getDeclaredMethods()) {
          if (accessor.getReturnType().getName().toString() === 'java.lang.String' &&
              accessor.getParameterTypes().length === 0) {
            return accessor.invoke(result, Java.array('java.lang.Object', [])).toString();
          }
        }
        return null;
      });
    } catch (_) { /* The metadata below reports unavailability without leaking SDK internals. */ }

    const task = await javaCall(() => {
      const action = Java.use('com.google.android.recaptcha.RecaptchaAction').custom('booking_utility');
      return Java.retain(client.executeTask.overload(
        'com.google.android.recaptcha.RecaptchaAction', 'long').call(client, action, 10000));
    });
    const result = await taskResult(task);
    const token = await javaCall(() => result.toString());
    if (!token) throw new Error('SDK returned an empty reCAPTCHA token');
    return {recaptcha: {token: token, siteKey: siteKey, expectedAction: 'booking_utility'},
      app_check_token: appCheckToken, issued_at: Date.now() / 1000};
  }
};
