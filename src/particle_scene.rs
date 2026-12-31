//! Local answer graphics. Only bounded geometry crosses the desktop worker pipe.
use eframe::egui::*;

#[derive(serde::Deserialize)]
pub struct Scene {
    title: String,
    caption: String,
    points: Vec<(i16, i16, u8, u8, u8)>,
    #[serde(default)]
    pins: Vec<[i16; 2]>,
    #[serde(default)]
    axes: bool,
}

impl Scene {
    pub fn parse(body: &str) -> Option<Self> {
        if body.len() > 180_000 {
            return None;
        }
        let scene: Self = serde_json::from_str(body).ok()?;
        let inside = |x: i16, y: i16| x.unsigned_abs() <= 92 && y.unsigned_abs() <= 75;
        (scene.title.len() <= 100
            && scene.caption.len() <= 180
            && (1..=6500).contains(&scene.points.len())
            && scene.pins.len() <= 2
            && scene.points.iter().all(|&(x, y, ..)| inside(x, y))
            && scene.pins.iter().all(|&[x, y]| inside(x, y)))
        .then_some(scene)
    }

    pub fn draw(&self, p: &Painter, c: Pos2, age: f32, listening: bool) {
        let t = (age / 0.85).clamp(0., 1.);
        let ease = 1. - (1. - t).powi(3);
        let origin = c - vec2(0., 22.);
        let sky = Color32::from_rgb(8, 17, 32);
        let accent = Color32::from_rgb(148, 212, 255);
        p.circle_filled(c, 120., sky);
        if !self.pins.is_empty() {
            p.circle_filled(origin, 65., Color32::from_rgb(15, 40, 78));
            p.circle_stroke(
                origin,
                65.,
                Stroke::new(1.0_f32, Color32::from_rgb(50, 109, 171)),
            );
        }
        if self.axes {
            for v in [vec2(90., 0.), vec2(0., 66.)] {
                p.line_segment(
                    [origin - v, origin + v],
                    Stroke::new(1.0_f32, Color32::from_rgb(58, 80, 102)),
                );
            }
        }
        // Batch the points into one mesh. A golden-angle spiral resolves into the answer.
        let mut mesh = Mesh::default();
        mesh.reserve_vertices(4 * self.points.len());
        mesh.reserve_triangles(2 * self.points.len());
        for (i, &(x, y, r, g, b)) in self.points.iter().enumerate() {
            let target = vec2(x as f32, y as f32);
            let pos = if t < 1. {
                let f = i as f32 / self.points.len() as f32;
                let start = Vec2::angled(i as f32 * 2.399963 + 2. * t) * (58. * f.sqrt());
                start * (1. - ease) + target * ease
            } else {
                target
            };
            let size = if self.pins.is_empty() { 1.85 } else { 1.48 };
            mesh.add_colored_rect(
                Rect::from_center_size(origin + pos, Vec2::splat(size)),
                Color32::from_rgb(r, g, b),
            );
        }
        p.add(Shape::mesh(mesh));
        for &[x, y] in &self.pins {
            let pin = origin + vec2(x as f32, y as f32);
            p.circle_filled(pin, 4. * ease, Color32::WHITE);
            p.circle_filled(pin, 2.7 * ease, Color32::from_rgb(255, 86, 38));
        }
        let label = |dy: f32, text: &str, size: f32, width: f32, color: Color32| {
            let font = FontId::proportional(size);
            let mut job = text::LayoutJob::simple_singleline(text.to_owned(), font, color);
            job.wrap.max_width = width;
            job.wrap.max_rows = 1;
            job.wrap.break_anywhere = true;
            let g = p.layout_job(job);
            p.galley(c + vec2(0., dy) - g.size() / 2., g, color);
        };
        label(
            63.,
            &self.title,
            if self.title.len() > 12 { 16. } else { 21. },
            176.,
            Color32::WHITE,
        );
        label(
            86.,
            if listening {
                "Listening…"
            } else {
                &self.caption
            },
            13.,
            145.,
            accent,
        );
    }
}

#[test]
fn validate_and_render_scene() {
    let body = r#"{"title":"Test","caption":"","points":[[1,2,255,0,0]],"pins":[[0,0]]}"#;
    assert!(Scene::parse(&body.replace("[1,2", "[100,2")).is_none());
    assert!(Scene::parse("{}").is_none());
    let scene = Scene::parse(body).unwrap();
    let ctx = Context::default();
    for age in [0., 0.45, 2.] {
        let out = ctx.run(Default::default(), |ctx| {
            scene.draw(&ctx.debug_painter(), pos2(120., 120.), age, false)
        });
        assert!(out.shapes.len() >= 7);
    }
}
