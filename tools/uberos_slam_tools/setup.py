from setuptools import find_packages, setup

package_name = 'uberos_slam_tools'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/worlds', ['worlds/tb3_sandbox_gt.sdf.xacro']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='UbeROS',
    maintainer_email='dev@uberos.local',
    description='SLAM trajectory logging and evaluation tools for the UbeROS workspace (ported from remrob-slam-lab).',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'eval_slam = uberos_slam_tools.eval_slam:main',
            'pose_logger = uberos_slam_tools.pose_logger:main',
            'gt_logger = uberos_slam_tools.gt_logger:main',
            'wander = uberos_slam_tools.wander:main',
            'bag_eval = uberos_slam_tools.bag_eval:main',
        ],
    },
)
