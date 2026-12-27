//! Star spiral and refracting photo reveal. Text and controls stay in device space.
#[path = "stars.rs"]
mod stars;
use eframe::egui::*;

#[derive(Default)]
pub struct Dream {
    sky: stars::Sky,
    photo: Option<TextureHandle>,
    pending: Option<ColorImage>,
    start: f64,
    seed: f32,
}

impl Dream {
    pub fn begin(&mut self, id: u64) {
        self.seed = id as f32 * 2.39996;
        self.sky.clear_photo();
        self.pending = None;
        self.photo = None;
    }

    pub fn receive_public(&mut self, hex: &str) {
        if hex.len() != 180 * 180 * 6 || !hex.is_ascii() {
            return;
        }
        let Ok(rgb) = (0..hex.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&hex[i..i + 2], 16))
            .collect::<Result<Vec<_>, _>>()
        else {
            return;
        };
        self.pending = Some(ColorImage::from_rgb([180, 180], &rgb));
    }

    pub fn receive(&mut self, hex: &str) {
        if hex.len() > 800_000 || !hex.is_ascii() || hex.len() % 2 != 0 {
            return;
        }
        let Ok(data) = (0..hex.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&hex[i..i + 2], 16))
            .collect::<Result<Vec<_>, _>>()
        else {
            return;
        };
        let Ok(photo) = image::load_from_memory(&data) else {
            return;
        };
        if photo.width() == 320 && photo.height() == 320 {
            self.pending = Some(ColorImage::from_rgb([320, 320], photo.to_rgb8().as_raw()));
        }
    }

    pub fn draw(
        &mut self,
        p: &Painter,
        center: Pos2,
        now: f64,
        reading: bool,
        level: f32,
        loading: bool,
    ) {
        if let Some(image) = self.pending.take() {
            self.sky.sample(p.ctx(), &image);
            self.photo = Some(
                p.ctx()
                    .load_texture("myme-dream", image, TextureOptions::LINEAR),
            );
            self.start = now;
        }
        let t = (now % 3600.) as f32;
        let age = self.photo.as_ref().map(|_| (now - self.start) as f32);
        if let Some(tex) = &self.photo {
            let fade = stars::smooth((age.unwrap_or_default() - 0.28) / 1.07);
            let mut mesh = Mesh::with_texture(tex.id());
            const N: u32 = 96;
            const ROWS: u32 = 36;
            let vertices = ((ROWS + 1) * (N + 1)) as usize;
            mesh.vertices.reserve(vertices);
            mesh.indices.reserve((ROWS * N * 6) as usize);
            let phase = t * 0.42 + self.seed;
            let drift = emath::Rot2::from_angle(0.55 * (phase * 0.62).sin() - 0.42);
            for ring in 0..=ROWS {
                let r = ring as f32 / ROWS as f32;
                for i in 0..=N {
                    let a = i as f32 * std::f32::consts::TAU / N as f32;
                    let v = Vec2::angled(a) * r;
                    let pos = center + v * 130.;
                    let q = drift * v;
                    let wave = (q.x * 3.2 + phase + 1.4 * q.y).sin();
                    let edge = (1. - r.powi(8)).max(0.);
                    // The image begins as a liquid swirl, then settles into its circular crop.
                    let twist = (1. - fade) * (0.72 * edge + 0.10 * wave);
                    let rotated = emath::Rot2::from_angle(twist) * v;
                    let ripple = (1. - fade) * 0.025 * wave;
                    let uv = pos2(0.5, 0.5) + rotated * (0.49 + ripple);
                    mesh.vertices.push(epaint::Vertex {
                        pos,
                        uv,
                        color: Color32::from_white_alpha((fade * edge * 250.) as u8),
                    });
                    if i > 0 && ring > 0 {
                        let k = ring * (N + 1) + i;
                        mesh.add_triangle(k - N - 2, k - N - 1, k);
                        mesh.add_triangle(k - N - 2, k, k - 1);
                    }
                }
            }
            p.add(Shape::mesh(mesh));
        }
        self.sky.draw(p, center, now, level, loading, age);
        p.circle_filled(
            center,
            139.,
            Color32::from_black_alpha(if reading { 122 } else { 8 }),
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn valid_photo_builds_tessellated_circular_art() {
        let ctx = Context::default();
        let mut dream = Dream::default();
        let rgb = vec![180u8; 320 * 320 * 3];
        let photo = image::RgbImage::from_raw(320, 320, rgb).unwrap();
        let mut cursor = std::io::Cursor::new(Vec::new());
        image::DynamicImage::ImageRgb8(photo)
            .write_to(&mut cursor, image::ImageFormat::Png)
            .unwrap();
        let png = cursor.into_inner();
        let hex = png.iter().map(|b| format!("{b:02x}")).collect::<String>();
        dream.begin(7);
        dream.receive(&hex);
        let output = ctx.run(RawInput::default(), |ctx| {
            let layer = LayerId::new(Order::Foreground, Id::new("test"));
            dream.draw(
                &ctx.layer_painter(layer),
                pos2(180., 180.),
                1.,
                false,
                0.,
                false,
            );
        });
        let primitives = ctx.tessellate(output.shapes, output.pixels_per_point);
        assert!(primitives.iter().any(
            |p| matches!(p.primitive, epaint::Primitive::Mesh(ref mesh) if !mesh.indices.is_empty())
        ));
    }
}
