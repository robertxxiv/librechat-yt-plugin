//! Speech to text for the YouTube plugin, on top of tinyasr. Audio on stdin: 16 kHz mono f32le.
//!
//!   listen detect VAD LID                                  prints the language code spoken
//!   listen transcribe VAD LID MODEL PARAGRAPHS LANG THREADS   prints one JSON object per line
//!
//! Lines are {"start":s,"text":"..."} or {"start":s,"end":s,"missed":s}: speech the model skipped.
//! tinyasr skips stretches of speech now and then, so each long gap is transcribed again alone.

use std::io::{Read, Write};
use tinyasr::{Models, Transcription, Word, lid};

const RATE: f32 = tinyasr::SAMPLE_RATE as f32;
/// tinyasr's default beam of 4 skips far more speech than greedy decoding.
const BEAM: usize = 1;
const GAP_SECONDS: f32 = 4.0;
const MISSED_SECONDS: f32 = 3.0;
/// The language detector listens to 30 seconds of speech.
const DETECT_SAMPLES: usize = 30 * tinyasr::SAMPLE_RATE as usize;

fn fail(message: impl std::fmt::Display) -> ! {
    eprintln!("{message}");
    std::process::exit(1)
}

fn read_samples(input: &mut impl Read) -> Option<Vec<f32>> {
    let mut bytes = Vec::with_capacity(640_000);
    input.take(640_000).read_to_end(&mut bytes).unwrap_or_else(|e| fail(e));
    let samples: Vec<f32> = bytes.chunks_exact(4).map(|b| f32::from_le_bytes(b.try_into().unwrap())).collect();
    (!samples.is_empty()).then_some(samples)
}

fn listener(vad: &str, model: &str) -> lid::Model {
    let mut listener = lid::Model::from_file(model).unwrap_or_else(|e| fail(e));
    listener.set_vad(&std::fs::read(vad).unwrap_or_else(|e| fail(e))).unwrap_or_else(|e| fail(e));
    listener
}

fn quoted(text: &str) -> String {
    let mut out = String::from("\"");
    for c in text.chars() {
        match c {
            '"' | '\\' => out.extend(['\\', c]),
            c if c < ' ' => out.push(' '),
            c => out.push(c),
        }
    }
    out + "\""
}

struct Transcript<'a> {
    models: &'a Models,
    listener: &'a lid::Model,
    language: &'a str,
    /// Audio from `end` on, kept to look into gaps.
    tail: Vec<f32>,
    /// Where the last word written ended, in samples.
    end: usize,
}

impl Transcript<'_> {
    fn say(&self, words: &[Word], offset: f32) {
        for sentence in words.split_inclusive(|w| w.text.trim_end().ends_with(['.', '?', '!'])) {
            let mut text = String::new();
            for word in sentence {
                if !word.join && !text.is_empty() {
                    text.push(' ');
                }
                text += word.text.trim();
            }
            println!("{{\"start\":{:.2},\"text\":{}}}", sentence[0].start + offset, quoted(&text));
        }
    }

    fn speech_seconds(&self, audio: &[f32]) -> f32 {
        self.listener.speech_ranges(audio).unwrap_or_default().iter().map(|(s, e)| (e - s) as f32 / RATE).sum()
    }

    /// Transcribes the silence between two words again if it holds speech.
    fn fill(&self, until: usize) {
        let gap = &self.tail[..(until.saturating_sub(self.end)).min(self.tail.len())];
        if gap.len() as f32 / RATE < GAP_SECONDS || self.speech_seconds(gap) < MISSED_SECONDS {
            return;
        }
        let mut again = Transcription::new(self.models, self.language, BEAM).unwrap_or_else(|e| fail(e));
        again.push(gap);
        again.finish();
        let offset = self.end as f32 / RATE;
        let mut heard = 0.0f32;
        for words in again {
            let mut first = 0;
            for (i, word) in words.iter().enumerate() {
                if word.start - heard >= GAP_SECONDS {
                    self.say(&words[first..i], offset);
                    first = i;
                    self.missing(gap, heard, word.start, offset);
                }
                heard = heard.max(word.end);
            }
            self.say(&words[first..], offset);
        }
        self.missing(gap, heard, gap.len() as f32 / RATE, offset);
    }

    fn missing(&self, gap: &[f32], from: f32, to: f32, offset: f32) {
        if to - from < GAP_SECONDS {
            return;
        }
        let end = ((to * RATE) as usize).min(gap.len());
        let missed = self.speech_seconds(&gap[((from * RATE) as usize).min(end)..end]);
        if missed >= MISSED_SECONDS {
            println!("{{\"start\":{:.2},\"end\":{:.2},\"missed\":{missed:.1}}}", from + offset, to + offset);
        }
    }

    fn add(&mut self, words: &[Word]) {
        let mut first = 0;
        for (i, word) in words.iter().enumerate() {
            let start = (word.start * RATE) as usize;
            if start > self.end + (GAP_SECONDS * RATE) as usize {
                self.say(&words[first..i], 0.0);
                first = i;
                self.fill(start);
            }
            let end = ((word.end * RATE) as usize).max(self.end);
            self.tail.drain(..(end - self.end).min(self.tail.len()));
            self.end = end;
        }
        self.say(&words[first..], 0.0);
        std::io::stdout().flush().ok();
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let mut input = std::io::stdin().lock();
    match args[..] {
        ["detect", vad, lid] => {
            let listener = listener(vad, lid);
            let mut speech = Vec::new();
            while speech.len() < DETECT_SAMPLES
                && let Some(samples) = read_samples(&mut input)
            {
                speech.extend(listener.speech(&samples).unwrap_or_default());
            }
            match listener.detect(&speech, &[]) {
                Some((language, _)) => println!("{language}"),
                None => fail("no speech"),
            }
        }
        ["transcribe", vad, lid, model, paragraphs, language, threads] => {
            let mut models = Models::load_file(model, vad).unwrap_or_else(|e| fail(e));
            models.set_para_file(Some(paragraphs.as_ref())).unwrap_or_else(|e| fail(e));
            models.set_threads(threads.parse().unwrap_or_else(|e| fail(e)));
            let listener = listener(vad, lid);
            let mut main = Transcription::new(&models, language, BEAM).unwrap_or_else(|e| fail(e));
            let mut transcript = Transcript { models: &models, listener: &listener, language, tail: Vec::new(), end: 0 };
            while let Some(samples) = read_samples(&mut input) {
                transcript.tail.extend(&samples);
                main.push(&samples);
                while let Some(words) = main.next() {
                    transcript.add(&words);
                }
            }
            main.finish();
            while let Some(words) = main.next() {
                transcript.add(&words);
            }
            transcript.fill(transcript.end + transcript.tail.len());
        }
        _ => fail("usage: listen detect|transcribe ..."),
    }
}
