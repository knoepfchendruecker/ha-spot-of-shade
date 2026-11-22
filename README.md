# WattMap

A heatmap of solar production over the position of the sun, for Home Assistant.

Every measurement of a power sensor is binned by the sun's azimuth and elevation
at that moment; each cell keeps the highest value it has ever seen. The result
is a grey-scale image where the x axis is the azimuth, the y axis the elevation,
and brightness is relative power — a fingerprint of what the installation
actually delivers for each patch of sky, including the shadow of that tree to
the south-west.

* one config entry per PV system (east and west roof on one house = two)
* UI configuration, history import from the recorder and/or long term
  statistics, optional CSV import and export
* no external dependencies: the PNG is written by the integration itself

Documentation is being written together with the first release.
