import { signal, Text, View, WebView } from "nsh";
import { Action, Panel } from "./ui";
import { t } from "./i18n";

/*
 * NSH 0.8.1 has no barcode API. `nsh-extra`'s Camera takes one photo and has no
 * decoder. The scanner therefore runs the browser's BarcodeDetector inside an
 * inline-HTML WebView (capabilities.webview.media "camera") and reads the code
 * from its `window.nsh.postMessage`. Every failure ends in a message; the barcode
 * field stays usable by keyboard or connected scanner.
 */

type ScanMessage = { type: "code"; value: string } | { type: "unsupported" | "denied" | "error" };

/** Reads one message from the scanner page; anything unexpected is an error. */
export function parseScanMessage(data: string): ScanMessage {
  try {
    const m = JSON.parse(data);
    if (m?.type === "code" && typeof m.value === "string" && m.value.trim())
      return { type: "code", value: m.value.trim() };
    if (m?.type === "unsupported" || m?.type === "denied") return { type: m.type };
  } catch {
    // Not JSON: an error, like any other unexpected message.
  }
  return { type: "error" };
}

/** What the user reads after each failure, with the manual route stated. */
export function scanFailure(type: "unsupported" | "denied" | "error" | "unavailable"): string {
  const base = t("Type the barcode or use a connected scanner instead.");
  if (type === "denied")
    return t(
      "Camera access was denied. Allow it in system settings, or type the barcode or use a connected scanner instead.",
    );
  if (type === "error") return t("The camera could not scan. %s", base);
  return t("Camera scanning is not available on this device. %s", base);
}

const page = `<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<style>html,body{margin:0;background:#000;height:100%}video{width:100%;height:100%;object-fit:cover}</style>
<video id="v" playsinline muted autoplay></video>
<script>
(async()=>{
  const post=(m)=>window.nsh.postMessage(JSON.stringify(m));
  try{
    if(!("BarcodeDetector" in window)||!navigator.mediaDevices?.getUserMedia)return post({type:"unsupported"});
    const want=["ean_13","ean_8","upc_a","upc_e","code_128","code_39","itf","qr_code"];
    const have=await BarcodeDetector.getSupportedFormats();
    const formats=want.filter((f)=>have.includes(f));
    if(!formats.length)return post({type:"unsupported"});
    const detector=new BarcodeDetector({formats});
    let stream;
    try{stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:"environment"}}});}
    catch(e){return post({type:e&&(e.name==="NotAllowedError"||e.name==="SecurityError")?"denied":"unsupported"});}
    const v=document.getElementById("v");v.srcObject=stream;await v.play();
    const timer=setInterval(async()=>{
      try{
        const found=await detector.detect(v);
        if(found.length&&found[0].rawValue){
          clearInterval(timer);stream.getTracks().forEach((t)=>t.stop());
          post({type:"code",value:found[0].rawValue});
        }
      }catch(e){}
    },250);
  }catch(e){post({type:"error"});}
})();
</script>`;

/**
 * A "Scan" button for a barcode field. `onScan` receives the decoded text. When the
 * camera cannot be used the user sees why and keeps the manual route. Export for
 * Stock and Shopping: `<ScanButton onScan={(code) => barcode.set(code)} />`.
 */
export function ScanButton(p: {
  onScan: (code: string) => void;
  /** Gets the reason the camera could not scan ('' when a new scan starts); show it near the field. */
  onProblem: (message: string) => void;
  disabled?: boolean;
}) {
  const open = signal(false);
  async function start() {
    p.onProblem("");
    let ok = false;
    try {
      ok = await WebView.available();
    } catch {
      ok = false;
    }
    if (ok) open.set(true);
    else p.onProblem(scanFailure("unavailable"));
  }
  function finish(data: string) {
    const m = parseScanMessage(data);
    open.set(false);
    if (m.type === "code") p.onScan(m.value);
    else p.onProblem(scanFailure(m.type));
  }
  return (
    <View class="gap-2">
      <Action
        label="Scan"
        accessibilityLabel="Scan barcode with camera"
        icon="scan"
        disabled={p.disabled}
        onPress={() => void start()}
      />
      <Panel open={open()} title="Scan a barcode" onClose={() => open.set(false)}>
        <View class="gap-3">
          <View class="h-[320px] rounded-lg overflow-hidden bg-secondary">
            {open() ? (
              <WebView
                html={page}
                scrollable={false}
                style={{ flex: 1 }}
                onMessage={(e) => finish(e.data)}
                onError={() => finish("")}
              />
            ) : null}
          </View>
          <Text class="text-[13px] text-muted-foreground">
            {t("Point the camera at the barcode. It fills the field when it is read.")}
          </Text>
        </View>
      </Panel>
    </View>
  );
}
