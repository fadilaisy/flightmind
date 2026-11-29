import { useEffect, useRef, useState } from "react";
import { SAMPLE_BYTES, SAMPLE_FILENAME, SAMPLE_URL, fetchSample } from "../domain/sample";
import { formatSize } from "../domain/upload";
import { STR } from "../strings";

interface Props {
  /** The sample, as the File an analyst would have dropped. */
  onFile: (file: File) => void;
  /** The sample could not be fetched. */
  onError: (message: string) => void;
}

/** "Try a sample recording" and a download link, under the drop zone of the Load page. */
export function SampleRecording({ onFile, onError }: Props) {
  const [loading, setLoading] = useState(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  async function load() {
    setLoading(true);
    try {
      const file = await fetchSample();
      if (alive.current) onFile(file);
    } catch {
      if (alive.current) onError(STR.sampleFailed);
    } finally {
      if (alive.current) setLoading(false);
    }
  }

  return (
    <div className="samplebox">
      <div className="samplerow">
        <button type="button" className="fbtn lg" disabled={loading} aria-busy={loading} onClick={() => void load()}>
          {loading ? STR.sampleLoading : STR.sampleTry}
        </button>
        <a className="fbtn lg plain" href={SAMPLE_URL} download={SAMPLE_FILENAME}>
          {STR.sampleDownload} (.pcap, {formatSize(SAMPLE_BYTES)})
        </a>
      </div>
      <p className="dropnote">{STR.sampleNote}</p>
    </div>
  );
}
