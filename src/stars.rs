//! Persistent points on a rotating spiral galaxy, in display points.
use eframe::egui::*;
use rand::{rngs::StdRng, Rng, SeedableRng};
use std::f32::consts::TAU;

struct Star {
    home: Vec2,
    target: Vec2,
    tint: Color32,
    pixel: Color32,
    phase: f32,
    size: f32,
    field: bool,
    flare: bool,
}

#[derive(Default)]
pub struct Sky {
    stars: Vec<Star>,
    glow: Option<TextureHandle>,
    last: Option<f64>,
    angle: f32,
    energy: f32,
    pull: f32,
}

pub fn smooth(x: f32) -> f32 {
    let x = x.clamp(0., 1.);
    x * x * (3. - 2. * x)
}

// Split each arm into a bright ridge and a fainter, offset dust lane.
fn orbit(arm: usize, r: f32, lane: f32) -> Vec2 {
    let winding = 2.60 * (1. + r / 17.).ln();
    Vec2::angled(arm as f32 * TAU / 3. + winding + lane) * r
}

impl Sky {
    fn populate(&mut self, ctx: &Context) {
        let mut rng = StdRng::seed_from_u64(713);
        let mut random = || rng.gen::<f32>();
        for i in 0..2350 {
            let field = i < 530;
            let u = random();
            let base = match i {
                0..530 => Vec2::angled(TAU * random()) * (128. * u.sqrt()),
                530..2220 => {
                    let arm = i % 3;
                    let r = 6. + (94. + 8. * arm as f32) * u.powf(0.76);
                    let lane = if random() < 0.32 { 0.24 } else { 0. };
                    orbit(arm, r, lane)
                }
                _ => Vec2::angled(TAU * random()) * (11. * u.powi(2)),
            };
            let scatter = if field {
                0.
            } else {
                (random() + random() - 1.) * (5. + 0.043 * base.length() + 22. * random().powi(4))
            };
            let tint = match random() {
                x if x < 0.065 => Color32::from_rgb(255, 191, 139),
                x if x < 0.64 => Color32::from_rgb(88, 169, 255),
                _ => Color32::from_rgb(235, 246, 255),
            };
            self.stars.push(Star {
                home: base + Vec2::angled(TAU * random()) * scatter,
                target: Vec2::angled(TAU * random()) * (125. * random().sqrt()),
                tint,
                pixel: Color32::WHITE,
                phase: TAU * random(),
                size: 0.60 + 1.55 * random().powi(8),
                field,
                flare: false,
            });
        }
        for home in [orbit(0, 75., 0.), orbit(1, 51., 0.24), orbit(2, 87., 0.)] {
            self.stars.push(Star {
                home,
                target: home,
                tint: Color32::WHITE,
                pixel: Color32::WHITE,
                phase: TAU * random(),
                size: 3.2,
                field: false,
                flare: true,
            });
        }
        let mut image = ColorImage::new([64, 64], Color32::TRANSPARENT);
        for (i, pixel) in image.pixels.iter_mut().enumerate() {
            let d =
                (vec2((i % 64) as f32, (i / 64) as f32) - Vec2::splat(31.5)).length_sq() / 1024.;
            *pixel = Color32::from_white_alpha((255. * (-5. * d).exp()) as u8);
        }
        self.glow = Some(ctx.load_texture("stellar bloom", image, TextureOptions::LINEAR));
    }

    pub fn clear_photo(&mut self) {
        for star in &mut self.stars {
            star.pixel = Color32::WHITE;
        }
    }

    pub fn sample(&mut self, ctx: &Context, image: &ColorImage) {
        if self.glow.is_none() {
            self.populate(ctx);
        }
        for star in &mut self.stars {
            let uv = Vec2::splat(0.5) + star.target * (0.49 / 130.);
            star.pixel = image[(
                (uv.x * image.width() as f32) as usize,
                (uv.y * image.height() as f32) as usize,
            )];
        }
    }

    pub fn draw(
        &mut self,
        p: &Painter,
        c: Pos2,
        now: f64,
        level: f32,
        loading: bool,
        age: Option<f32>,
    ) {
        if self.glow.is_none() {
            self.populate(p.ctx());
        }
        let dt = (now - self.last.replace(now).unwrap_or(now)).clamp(0., 0.1) as f32;
        let rate = if level > self.energy { 12. } else { 4. };
        self.energy += (level - self.energy) * (1. - (-rate * dt).exp());
        self.pull += ((loading as u8 as f32) - self.pull) * (1. - (-3. * dt).exp());
        self.angle = (self.angle + dt * (0.033 + 0.18 * self.energy + 0.31 * self.pull)) % TAU;

        let field_rot = emath::Rot2::from_angle(-0.19 * self.angle.sin());
        let t = now as f32;
        let age = age.unwrap_or(0.);
        let fade = smooth(age / 1.35);
        let mut lights = Mesh::with_texture(self.glow.as_ref().unwrap().id());
        let mut pixels = Mesh::default();
        let uv = Rect::from_min_max(Pos2::ZERO, pos2(1., 1.));
        let mut light = |pos, size, color| {
            lights.add_rect_with_uv(Rect::from_center_size(pos, size), uv, color)
        };
        let winding = 0.33 * (t * 0.16).sin() + self.pull * 0.78 + self.energy * 0.16;
        let scale = 1. + 0.012 * (t * 0.85).sin() + 0.062 * self.energy - 0.15 * self.pull;
        let origin = vec2(0., -10.);
        let bloom = Color32::from_rgb(48, 142, 255);
        light(
            c + origin,
            Vec2::splat(62. + self.energy * 14.),
            bloom.gamma_multiply(0.67 * (1. - fade)),
        );
        light(
            c + origin,
            Vec2::splat(17. + self.energy * 4.),
            Color32::from_rgb(196, 232, 255).gamma_multiply(0.84 * (1. - fade)),
        );
        for star in &self.stars {
            if age >= 1.35 && !star.field {
                continue;
            }
            let wave = (t * (0.7 + star.phase * 0.12) + star.phase * 5.).sin();
            let mut pos = if star.field {
                field_rot * star.home
            } else {
                let radius = star.home.length() / 110.;
                let rot = emath::Rot2::from_angle(self.angle + winding * (1. - radius));
                let mut disk = rot * star.home * (scale + 0.01 * wave);
                disk.y *= 0.83 + 0.055 * (t * 0.12).sin();
                origin
                    + emath::Rot2::from_angle(-0.32) * disk
                    + Vec2::angled(star.phase) * wave * 0.82
            };
            // Keep the rotating arms inside the lens and away from status text.
            let radius = pos.length();
            let rim = 1. - smooth((radius - 111.) / 15.);
            if rim == 0. && age == 0. {
                continue;
            }
            let clearance = 1. - 0.97 * smooth((pos.y - 47.) / 25.);
            let opacity = if star.field {
                0.68 - 0.49 * fade
            } else {
                1. - fade
            };
            let intensity = rim * clearance * opacity * (0.79 + 0.21 * wave + 0.25 * self.energy);
            let size = star.size * (1. + 0.18 * self.energy + 0.09 * wave);
            if age > 0. && !star.field {
                let progress = smooth((age - 0.045 * star.phase) / 0.83);
                pos = emath::Rot2::from_angle(-0.64 * progress)
                    * pos
                    * (126. / radius.max(126.))
                    * (1. - progress)
                    + star.target * progress;
                let width = 1. + 3.4 * progress;
                pixels.add_colored_rect(
                    Rect::from_center_size(c + pos, Vec2::splat(width)),
                    star.pixel.gamma_multiply(
                        (rim + (1. - rim) * progress)
                            * progress
                            * (1. - smooth((age - 0.82) / 0.53)),
                    ),
                );
            }
            let center = c + pos;
            light(
                center,
                Vec2::splat(size * 2.),
                star.tint.gamma_multiply(intensity),
            );
            if star.size > 1.5 {
                light(
                    center,
                    Vec2::splat(size * 7.5),
                    star.tint.gamma_multiply(0.27 * intensity),
                );
            }
            if star.flare {
                for extent in [vec2(19., 1.1), vec2(1.1, 19.)] {
                    light(center, extent, Color32::WHITE.gamma_multiply(intensity));
                }
            }
        }
        p.add(Shape::mesh(lights));
        if !pixels.is_empty() {
            p.add(Shape::mesh(pixels));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn audio_and_loading_ease_in_and_release() {
        let ctx = Context::default();
        let mut sky = Sky::default();
        let _ = ctx.run(RawInput::default(), |ctx| {
            let p = ctx.layer_painter(LayerId::background());
            sky.draw(&p, Pos2::ZERO, 0., 0., false, None);
            sky.draw(&p, Pos2::ZERO, 0.05, 1., true, None);
            let peak = sky.energy;
            let pull = sky.pull;
            assert!(peak > 0. && peak < 1. && pull > 0. && pull < 1.);
            sky.draw(&p, Pos2::ZERO, 0.1, 0., false, None);
            assert!(sky.energy > 0. && sky.energy < peak);
            assert!(sky.pull > 0. && sky.pull < pull);
        });
    }

    #[test]
    fn dispersion_uses_photo_colors_and_forgets_them_on_reset() {
        let ctx = Context::default();
        let mut sky = Sky::default();
        sky.sample(&ctx, &ColorImage::new([320, 320], Color32::RED));
        assert!(sky.stars.iter().all(|s| s.pixel == Color32::RED));
        sky.clear_photo();
        assert!(sky.stars.iter().all(|s| s.pixel == Color32::WHITE));
    }
}
