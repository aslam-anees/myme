use eframe::egui::*;

// Match the enclosure coordinates in scripts/render_body.py.
pub const SIZE: Vec2 = Vec2::new(384., 388.);
pub const CENTER: Vec2 = Vec2::new(192., 188.);
const HOME: Vec2 = Vec2::new(167., -76.);
const ACTION: Vec2 = Vec2::new(-127., 127.);
const MIC: Vec2 = Vec2::new(100., -130.);

pub fn on_home(offset: Vec2) -> bool {
    let d = offset - HOME;
    d.x.abs() < 12. && d.y.abs() < 30.
}

pub fn on_action(offset: Vec2) -> bool {
    (offset - ACTION).length_sq() <= 24. * 24.
}

pub fn on_roller(offset: Vec2) -> bool {
    let angle = (offset.x - offset.y).atan2(-offset.x - offset.y);
    angle.abs() < 0.37 && (163. ..=182.).contains(&offset.length())
}

const ROLLER_RECT_MIN: Vec2 = Vec2::new(11., 7.);
const ROLLER_SIZE: Vec2 = Vec2::splat(111.);
const ROLLER_TRAVEL: Vec2 = Vec2::splat(2.);

pub struct Shell {
    body: TextureHandle,
    roller: TextureHandle,
    wordmark: TextureHandle,
}

fn texture(ctx: &Context, name: &str, png: &[u8]) -> TextureHandle {
    let rgba = image::load_from_memory(png)
        .expect("bundled enclosure texture")
        .to_rgba8();
    ctx.load_texture(
        name,
        ColorImage::from_rgba_unmultiplied([rgba.width() as usize, rgba.height() as usize], &rgba),
        TextureOptions::LINEAR,
    )
}

impl Shell {
    pub fn new(ctx: &Context) -> Self {
        Self {
            body: texture(ctx, "Titanium", include_bytes!("../assets/titanium.png")),
            roller: texture(
                ctx,
                "Titanium roller",
                include_bytes!("../assets/titanium-roller.png"),
            ),
            wordmark: texture(
                ctx,
                "MyMe wordmark",
                include_bytes!("../assets/myme-wordmark.png"),
            ),
        }
    }

    pub fn draw(
        &self,
        p: &Painter,
        c: Pos2,
        hover: Option<Pos2>,
        mic: bool,
        roller_down: bool,
        action_down: bool,
    ) {
        let origin = c - CENTER;
        let inset = p
            .ctx()
            .animate_bool_with_time(Id::new("roller-travel"), roller_down, 0.12);
        let uv = Rect::from_min_max(Pos2::ZERO, pos2(1., 1.));
        p.image(
            self.roller.id(),
            Rect::from_min_size(
                origin + ROLLER_RECT_MIN + ROLLER_TRAVEL * inset,
                ROLLER_SIZE,
            ),
            uv,
            Color32::WHITE,
        );
        p.image(
            self.body.id(),
            Rect::from_min_size(origin, SIZE),
            uv,
            Color32::WHITE,
        );
        if hover.is_some_and(|h| on_home(h - c)) {
            p.rect_filled(
                Rect::from_center_size(c + HOME, vec2(8., 47.)),
                4.,
                highlight(p.ctx()),
            );
        }
        let action_hover = hover.is_some_and(|h| on_action(h - c));
        let press = p
            .ctx()
            .animate_bool_with_time(Id::new("action-travel"), action_down, 0.09);
        self.draw_action(p, c + ACTION, action_hover, press);
        if mic {
            let center = c + MIC;
            p.circle_filled(
                center,
                5.,
                Color32::from_rgba_unmultiplied(255, 151, 44, 24),
            );
            p.circle_filled(center, 2.6, Color32::from_rgb(253, 163, 57));
            p.circle_filled(center, 1.25, Color32::from_rgb(255, 231, 173));
        }
    }

    fn draw_action(&self, p: &Painter, center: Pos2, hover: bool, press: f32) {
        if hover {
            p.circle_filled(center, 18.3, Color32::from_white_alpha(22));
        }
        p.circle_filled(center, 18.3, Color32::from_black_alpha((54. * press) as u8));
        let texture_size = self.wordmark.size_vec2();
        let mark_size = texture_size * (30. / texture_size.x);
        let mark = Rect::from_center_size(center + vec2(0., 0.5 * press), mark_size);
        let uv = Rect::from_min_max(Pos2::ZERO, pos2(1., 1.));
        p.image(self.wordmark.id(), mark, uv, Color32::WHITE);
    }
}

fn highlight(ctx: &Context) -> Color32 {
    if ctx.input(|i| i.pointer.primary_down()) {
        Color32::from_black_alpha(68)
    } else {
        Color32::from_white_alpha(20)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn control_hit_areas_follow_the_visible_enclosure() {
        assert!(on_home(HOME));
        assert!(on_action(ACTION));
        assert!(on_roller(vec2(-124., -124.)));
        assert!(on_roller(vec2(-85., -154.)));
        assert!(!on_roller(vec2(-110., -110.)));
        assert!(!on_action(HOME));
        assert!(!on_action(vec2(-124., -124.)));
        for hit in [on_home, on_action, on_roller] {
            assert!(!hit(Vec2::ZERO));
        }
    }
}
