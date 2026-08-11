from pathlib import Path, PurePosixPath

import rerun.blueprint as rrb


def create_blueprint(
    image_name_list: list[Path], log_path: PurePosixPath
) -> rrb.Blueprint:
    # only show the 3D point cloud/mesh view; per-image pinhole content and
    # confidence maps are logged but intentionally not surfaced in the blueprint
    view_3d = rrb.Spatial3DView(
        origin=f"{log_path}",
        contents=[
            "+ $origin/**",
            *[
                f"- /{log_path}/camera_{i}/pinhole/depth"
                for i in range(len(image_name_list))
            ],
        ],
    )
    blueprint = rrb.Blueprint(
        rrb.Horizontal(contents=[view_3d]),
        collapse_panels=True,
    )
    return blueprint
