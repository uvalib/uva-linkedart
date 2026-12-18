/************************************
 Written by Ethan Gruber, ewg4x@virginia.edu
 Library: jQuery, Leaflet
 Date modified: December 2026
 Description: JQuery code for displaying Leaflet maps, UniversalViewer IIIF viewer, and ajax-based
 	lists of related objects based on underlying SPARQL queries for Linked Art prototype webapp
 ************************************/
$(document).ready(function () {
    uri = getURLParameter('uri')	
	
    if ($('#map').length > 0) {
        initialize_map(uri);
    }
    
	if ($('#uv').length > 0) {
	    const data = {
	        manifest: $('#iiif-manifest').text(),
	        embedded: true // needed for codesandbox frame
	    };
	    
	    uv = UV.init("uv", data);
	}
	
	if ($('#objects-container').length > 0) {		
		page = getURLParameter('page')
		
		params = {"uri": "", "page": ""}
		if (!(uri == 'null' || uri == null || uri == undefined)) {
			params["uri"] = uri
		}
		if (!(page == 'null' || page == null || page == undefined)) {
			params["page"] = page
		}
		
		url = $('#get-object-path').text()
		
		$. get (url, {
            page: params["page"], uri: params["uri"]
        },
        function (data) {
            $('#objects-container').html(data);
        });
	}
	
	//make ajax results pageable
	$('#objects-container').on('click', 'a.page-link', function (event) {
	    var href = url + $(this).attr('href');
		$("#objects-container" ).load(href)
	    return false;
	});
	
});

function initialize_map(uri) {
    //initialize Leaflet and call GeoJSON via ajax
    var osm = L.tileLayer(
    'http://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: 'OpenStreetMap',
        maxZoom: 12
    });
    
    var map = new L.Map('map', {
        center: new L.LatLng(0, 0),
        zoom: 2,
        layers:[osm]
    });
    
	if (uri == 'null' || uri == null || uri == undefined) {
		url = $('#geo-path').text();
	} else {
		url = $('#geo-path').text() + "?uri=" + uri;
	}
	
    var pointLayer = L.geoJson.ajax(url, {
        onEachFeature: onEachFeature,
        pointToLayer: renderPoints
    }).addTo(map);
    
    pointLayer.on('data:loaded', function () {
        map.fitBounds(pointLayer.getBounds());
    }.bind(this));
    
    /*****
     * Features for manipulating layers
     *****/
    function renderPoints(feature, latlng) {
        var fillColor;
        switch (feature.properties.type) {
            case 'productionPlace':
			case 'place':
	            fillColor = '#6992fd';
	            break;
            case 'subjectPlace':
            	fillColor = '#a1d490';
        }
        
        return new L.CircleMarker(latlng, {
            radius: feature.properties.radius,
            fillColor: fillColor,
            color: "#000",
            weight: 1,
            opacity: 1,
            fillOpacity: 0.6
        });
    }
    
    function onEachFeature (feature, layer) {
		var type = "Place";
		if (feature.properties.type == 'productionPlace') {
			type = "Production Place"
		} else if (feature.properties.type == 'subjectPlace') {
			type = "Subject Place"
		}
        var label = feature.name;
        
		uri = feature.properties.gazetteer_uri;
		
        str = '<strong> ' + type + ': </strong>' + '<a href="' + $('#get-entity-path').text() + "?uri=" + uri + '">' + label + '</a>';
        
        layer.bindPopup(str);
    }
}

function getURLParameter(name) {
    return decodeURI(
    (RegExp(name + '=' + '(.+?)(&|$)').exec(location.search) ||[, null])[1]);
}