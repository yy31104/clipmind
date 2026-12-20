"use strict";
// This excerpt mirrors docs/data/real-talk-ui-demo.json. The final two
// lines continue the same sentence and explanation from the recording.
const xous = [
  {
    "at": 714,
    "kind": "screen",
    "text": "The Three Ownership Types: Function Calls\nPOWER CYCLES\narg'may be accessed but not modified\nfn _borrow（b： &String）｛•・｝\n3903\nPOWER CYCLES"
  },
  {
    "at": 711,
    "kind": "speech",
    "text": "And from these rules, you actually get this motif that gets repeated in Rust,"
  },
  {
    "at": 717,
    "kind": "speech",
    "text": "where you have things that are either move, borrow, or mutable borrow."
  },
  {
    "at": 721.76,
    "kind": "speech",
    "text": "So in the first function there, A is a string that is moved when you make this function call,"
  },
  {
    "at": 726,
    "kind": "speech",
    "text": "which means it's no longer available in the source function."
  },
  {
    "at": 729,
    "kind": "speech",
    "text": "B there is borrowed, which means that we now know that no other part of this program during"
  },
  {
    "at": 737.6,
    "kind": "speech",
    "text": "the course of this function will be able to update that value. It's fixed."
  },
  {
    "at": 741.46,
    "kind": "speech",
    "text": "And in contrast, the third value there is mutable, and we know that nobody else will have a copy of that."
  }
];
