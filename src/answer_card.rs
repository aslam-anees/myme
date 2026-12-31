//! Compact visualizations for complete, bounded local answer formats.
//! Anything longer or unfamiliar stays in the scrollable text view.
use eframe::egui::*;
use std::f32::consts::TAU;

#[derive(Debug, PartialEq)]
pub enum Card<'a> {
    Clock {
        time: &'a str,
        place: &'a str,
        minutes: u32,
    },
    Bill {
        amount: &'a str,
        people: u32,
    },
}

pub fn parse(text: &str) -> Option<Card<'_>> {
    let body = text.trim().strip_suffix('.')?;
    if let Some(rest) = body.strip_prefix("It's ") {
        let (time, place) = rest.split_once(" in ").unwrap_or((rest, "Local time"));
        let (digits, period) = time.split_once(' ')?;
        let (hour, minute) = digits.split_once(':')?;
        if !matches!(period, "AM" | "PM")
            || minute.len() != 2
            || hour.len() > 2
            || place.is_empty()
            || place.len() > 14
            || !place.chars().all(|c| c.is_alphabetic() || c == ' ')
        {
            return None;
        }
        let h = hour.parse::<u32>().ok()?;
        let m = minute.parse::<u32>().ok()?;
        if (1..=12).contains(&h) && m < 60 {
            return Some(Card::Clock {
                time,
                place,
                minutes: (h % 12) * 60 + m,
            });
        }
    }
    let (amount, count) = body.strip_suffix(" people")?.split_once(" each for ")?;
    let (whole, cents) = amount.strip_prefix('$')?.split_once('.')?;
    let people = count.parse::<u32>().ok()?;
    if whole.is_empty()
        || whole.len() > 5
        || cents.len() != 2
        || !whole
            .bytes()
            .chain(cents.bytes())
            .all(|c| c.is_ascii_digit())
        || !(2..=12).contains(&people)
    {
        return None;
    }
    Some(Card::Bill { amount, people })
}

pub fn draw(p: &Painter, c: Pos2, card: Card<'_>, age: f32) {
    let t = 1. - (1. - age.clamp(0., 1.)).powi(4);
    let origin = c - vec2(0., 32.);
    let radial = |turn: f32| Vec2::angled(TAU * (turn - 0.25));
    let blue = Color32::from_rgb(146, 213, 255);
    let mint = Color32::from_rgb(110, 247, 201);
    let label = |y: f32, text: &str, size: f32, color: Color32| {
        p.text(
            c + vec2(0., y),
            Align2::CENTER_CENTER,
            text,
            FontId::proportional(size),
            color,
        );
    };
    match card {
        Card::Clock {
            time,
            place,
            minutes,
        } => {
            p.circle_filled(c, 120., Color32::from_rgb(6, 16, 38));
            for i in 0..60 {
                let v = radial(i as f32 / 60.);
                let major = i % 5 == 0;
                p.circle_filled(
                    origin + v * (55. + (1. - t) * 12.),
                    if major { 2. } else { 0.9 },
                    if major {
                        blue
                    } else {
                        Color32::from_rgb(66, 100, 147)
                    },
                );
            }
            for (period, length, width, color) in
                [(720., 29., 4., Color32::WHITE), (60., 44., 2.5, blue)]
            {
                let turn = (minutes as f32 / period).fract();
                let end = origin + radial(turn - (1. - t) * 0.25) * length;
                p.line_segment([origin, end], Stroke::new(width, color));
                p.circle_filled(end, width / 2., color);
            }
            p.circle_filled(origin, 4., Color32::from_rgb(255, 134, 82));
            label(49., time, 27., Color32::WHITE);
            label(78., place, 15., blue);
        }
        Card::Bill { amount, people } => {
            p.circle_filled(c, 120., Color32::from_rgb(3, 30, 29));
            let n = people as f32;
            let radius = (42. * (std::f32::consts::PI / n).sin() * 0.87).min(24.);
            // Distribute equal areas along a golden-angle spiral, then separate the shares.
            for i in 0..people {
                let center = origin + radial((i as f32 + 0.5) / n) * (42. * t);
                let dots = 480 / people;
                for j in 0..dots {
                    let f = (j as f32 + 0.5) / dots as f32;
                    let v = radial(j as f32 * 0.381966 + (1. - t) * 0.3);
                    p.circle_filled(
                        center + v * (radius * f.sqrt()),
                        (radius / 15.).max(1.),
                        if f > 0.87 { Color32::WHITE } else { mint },
                    );
                }
            }
            label(47., amount, 27., Color32::WHITE);
            label(77., &format!("Each of {people}"), 15., mint);
        }
    }
}

#[test]
fn exact_answers_only() {
    assert!(matches!(
        parse("It's 12:03 PM in Tokyo."),
        Some(Card::Clock { minutes: 3, .. })
    ));
    assert!(matches!(
        parse("$55.20 each for 4 people."),
        Some(Card::Bill { people: 4, .. })
    ));
    for text in [
        "It's 2:73 AM.",
        "$4.00 each for 0 people.",
        "It's 9:15 PM. More.",
        "$4.00 each for 15 people.",
    ] {
        assert!(parse(text).is_none());
    }
}
