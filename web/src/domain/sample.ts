/** The synthetic sample recording bundled with the app (web/public/samples, made by scripts/make_sample_recording.py). */
export const SAMPLE_FILENAME = "flightmind-sample-cat021.pcap";

/** Size of the bundled file in bytes. web/tests/loadSample.test.tsx fails when it drifts from the file. */
export const SAMPLE_BYTES = 749688;

/** Where the app serves the sample from, whatever the base path of the deployment. */
export const SAMPLE_URL = `${import.meta.env.BASE_URL}samples/${SAMPLE_FILENAME}`;

/** A classic little-endian pcap starts with these four bytes. A missing file often comes back as an HTML page instead. */
const PCAP_MAGIC = [0xd4, 0xc3, 0xb2, 0xa1];

/** Fetch the sample and wrap it as the File an analyst would have dropped. Throws when it is not a pcap. */
export async function fetchSample(): Promise<File> {
  const res = await fetch(SAMPLE_URL);
  if (!res.ok) throw new Error(`The server answered ${res.status} for ${SAMPLE_URL}.`);
  const bytes = new Uint8Array(await res.arrayBuffer());
  if (bytes.length < PCAP_MAGIC.length || !PCAP_MAGIC.every((b, i) => bytes[i] === b)) {
    throw new Error(`${SAMPLE_URL} is not a pcap file.`);
  }
  return new File([bytes], SAMPLE_FILENAME, { type: "application/vnd.tcpdump.pcap" });
}
