// The private worker sends only the expression number for each turn/phrase.
macro_rules! faces {
    ($($name:ident = $id:literal, $ms:literal;)+) => {
        #[derive(Clone, Copy, Debug, PartialEq, Eq)]
        #[repr(u8)]
        pub enum Face { $($name = $id,)+ }
        impl Face {
            #[cfg(all(feature="desktop", test))]
            pub const ALL: &'static [Face] = &[$(Face::$name,)+];
            #[cfg(feature="desktop")]
            pub fn parse(value: &str) -> Option<Self> {
                match value { $(stringify!($id) => Some(Self::$name),)+ _ => None }
            }
        }
    }
}
faces! {
    Sleep = 1,3600; Drool = 2,3600; Woozy = 4,3600; Fever = 6,3600;
    Money = 7,3600; Mischief = 8,3500; Clap = 10,3080; Yes = 11,3120;
    No = 12,3480; Wave = 13,3600; Flex = 14,3600; Touched = 16,3600;
    Sweat = 17,3600; Laugh = 18,3600; HappyTears = 19,3420; Halo = 20,3600;
    Love = 21,3600; Kiss = 22,3600; Silly = 23,3420; Huh = 24,3600;
    Nerd = 25,3600; Stars = 26,3500; Party = 27,3480; Smirk = 28,3400;
    Pensive = 29,3600; Sob = 30,3520; Angry = 31,3460; MindBlown = 32,3600;
    Hot = 33,3600; Cold = 34,3600; Fear = 35,3540; Giggle = 36,3600;
    Melt = 37,3600; Neutral = 38,3600; Deadpan = 39,3600; Dismay = 40,3600;
}
use Face::*;

impl Face {
    pub fn cue(text: &str) -> Option<Self> {
        // Match complete words, including contractions from both ASR and TTS.
        let mut s = String::from(" ");
        for c in text.chars() {
            if c.is_alphanumeric() {
                s.push(c.to_ascii_lowercase());
            } else if matches!(c, '\'' | '’') {
                s.push('\'');
            } else if !s.ends_with(' ') {
                s.push(' ');
            }
        }
        if !s.ends_with(' ') {
            s.push(' ');
        }
        // First match wins. Negative cues precede humor and celebrations.
        const RULES: &[(Option<Face>, &str)] = &[
            (Some(Neutral), "not sad|not angry|not sick|not scared|not afraid|not crying|no fever|not tired"),
            (Some(Pensive), "sorry to hear|passed away|died|grief|lost my|lost money|out of money|hurt|hurting|depressed|heartbroken|sad|sorry for your loss|lonely|bad day|having a hard time|unhappy|not happy|not funny|not a joke|not in the mood"),
            (Some(Dismay), "emergency|danger|in trouble|terrible news|oh no|failed|unavailable|unable to|couldn't|cannot|can't find|can't connect|could not|did not work|didn't work|went wrong"),
            (Some(Fever), "feeling sick|i am sick|i'm sick|fever|feeling ill|flu|unwell"),
            (Some(Fear), "afraid|scared|terrified|spooky|horror"),
            (Some(Melt), "overwhelmed|exhausted|burned out|melting"),
            (Some(Sob), "sobbing|made me cry"),
            (Some(Angry), "i'm angry|i'm furious|i am angry|so angry|rage mode|angry cat"),
            (Some(Woozy), "i'm confused|i am confused|makes my head spin|woozy|jet lag"),
            (None, "don't|isn't|wasn't|not|never|no longer|didn't|can't"),
            (Some(Party), "happy birthday|birthday party|congratulations|celebrate|happy new year|we won"),
            (Some(HappyTears), "crying with joy|happy tears|tears of joy|so relieved|finally made it"),
            (Some(Sob), "crying"),
            (Some(Clap), "well done|bravo|i did it|i passed|great job|proud of you"),
            (Some(Touched), "thank you so much|means a lot|so kind|touched"),
            (Some(Halo), "you're welcome|my pleasure|glad to help|happy to help|thanks|thank you"),
            (Some(Kiss), "kiss|kisses|mwah"),
            (Some(Love), "i love|adorable|so cute|beautiful"),
            (Some(Sleep), "good night|goodnight|sleepy|bedtime|time to sleep"),
            (Some(Cold), "freezing|ice cold|snowing|blizzard|very cold"),
            (Some(Hot), "heat wave|heatwave|scorching|very hot|boiling hot"),
            (Some(Drool), "delicious|hungry|yummy|pizza|recipe|dessert|chocolate"),
            (Some(Money), "price|cost|budget|discount|dollars|money"),
            (Some(Flex), "workout|exercise|you've got this|let's do this|motivate me|stronger"),
            (Some(Mischief), "prank|evil laugh|mischief|villain"),
            (Some(Deadpan), "deadpan|dry humor|dry humour|poker face|boring"),
            (Some(Smirk), "sarcasm|sarcastic|nice try|guess who|gotcha"),
            (Some(Giggle), "secret|oops|giggle|pun"),
            (Some(Laugh), "hahaha|haha|lol|hilarious|that's funny|laughing"),
            (Some(Silly), "joke|silly|make me laugh|knock knock"),
            (Some(Sweat), "awkward|close call|that was close|my mistake"),
            (Some(MindBlown), "mind blowing|mind blown|blows my mind|unbelievable|did you know"),
            (Some(Stars), "wow|amazing|awesome|incredible|excited"),
            (Some(No), "thumbs down|bad idea|i disagree|no way"),
            (Some(Yes), "thumbs up|absolutely|all set|done|connected|yes|saved"),
            (Some(Wave), "hello|hi|hey|good morning|goodbye|bye|see you"),
            (Some(Huh), "huh|what do you mean|say that again|clarify"),
            (Some(Nerd), "explain|calculate|science|math|how does|what is|how many|search"),
            (Some(Neutral), "stay neutral|just listen"),
        ];
        for &(face, cues) in RULES {
            if cues.split('|').any(|cue| {
                s.match_indices(cue).any(|(i, _)| {
                    i > 0
                        && s.as_bytes()[i - 1] == b' '
                        && s.as_bytes().get(i + cue.len()) == Some(&b' ')
                })
            }) {
                return face;
            }
        }
        None
    }

    pub fn signal(text: &str) -> String {
        Self::cue(text)
            .map(|f| (f as u8).to_string())
            .unwrap_or_default()
    }

    #[cfg(feature = "desktop")]
    pub fn reply(self, phrase: Option<Self>) -> Self {
        let sensitive = |face| matches!(face, Pensive | Dismay | Fever | Fear | Melt | Sob | Angry);
        match phrase {
            Some(f) if sensitive(f) => f,
            _ if sensitive(self) => self,
            Some(Nerd | Wave | Yes) if !matches!(self, Neutral | Huh | Nerd | Wave) => self,
            Some(f) => f,
            None => match self {
                Silly => Giggle,
                Giggle => Laugh,
                Huh => Nerd,
                _ => self,
            },
        }
    }
}

#[cfg(all(test, feature = "desktop"))]
mod tests {
    use super::*;
    #[test]
    fn protocol_cues_round_trip() {
        let examples = [
            "sleepy",
            "hungry",
            "jet lag",
            "fever",
            "budget",
            "prank",
            "bravo",
            "all set",
            "bad idea",
            "hello",
            "workout",
            "so kind",
            "awkward",
            "haha",
            "tears of joy",
            "thanks",
            "adorable",
            "mwah",
            "joke",
            "huh",
            "explain",
            "wow",
            "congratulations",
            "gotcha",
            "sad",
            "sobbing",
            "I'm furious",
            "mind blown",
            "heat wave",
            "freezing",
            "scared",
            "oops",
            "exhausted",
            "just listen",
            "deadpan",
            "failed",
        ];
        assert_eq!(examples.len(), Face::ALL.len());
        for (&face, text) in Face::ALL.iter().zip(examples) {
            assert_eq!(Face::parse(&Face::signal(text)), Some(face), "{text}");
        }
        for id in ["3", "5", "9", "15", "0", "41"] {
            assert_eq!(Face::parse(id), None);
        }
    }
    #[test]
    fn tone_and_boundaries() {
        assert_eq!(Face::cue("I'll see you"), Some(Wave));
        assert_eq!(Face::cue("this is moneyless"), None);
        assert_eq!(Face::cue("I didn’t win the birthday party"), None);
        assert_eq!(Face::cue("I feel sad, tell me a joke"), Some(Pensive));
        assert_eq!(Pensive.reply(Some(Laugh)), Pensive);
        assert_eq!(Party.reply(Some(Dismay)), Dismay);
        assert_eq!(Silly.reply(None).reply(None), Laugh);
    }
}
