require 'csv'
require 'json'
require 'open-uri'
require 'rdoc'
require 'rdoc/markdown'

require 'optparse'

options = {}
parser = OptionParser.new do |cli|
  cli.banner = 'Usage: ruby read-examples.rb [options] known-rule-docs.tsv > examples.json'
  cli.on('--fail-heading TITLE') { |value| options[:fail_heading] = value }
  cli.on('--pass-heading TITLE') { |value| options[:pass_heading] = value }
  cli.on('--fail-marker LINE') { |value| (options[:fail_marker] ||= []) << value }
  cli.on('--pass-marker LINE') { |value| (options[:pass_marker] ||= []) << value }
  cli.on('--fail-caption TEXT') { |value| (options[:fail_caption] ||= []) << value }
  cli.on('--pass-caption TEXT') { |value| (options[:pass_caption] ||= []) << value }
  cli.on('--draft-tsv PATH', 'Write matched pairs in report TSV format') { |value| options[:draft_tsv] = value }
  cli.on('--briefs PATH', 'Write one JSONL review record per rule') { |value| options[:briefs] = value }
  cli.on('--docs-template URL', 'Expand version and label in a verified tagged Markdown URL') { |value| options[:docs_template] = value }
  cli.on('--namespace PREFIX', 'Prefix bare rule labels from release-list TSV input') { |value| options[:namespace] = value }
end
parser.parse!
abort parser.to_s unless ARGV.length == 1

def parse_document(text)
  heading = nil
  caption = nil
  sections = []
  RDoc::Markdown.parse(text).parts.each do |part|
    case part
    when RDoc::Markup::Heading
      heading = part.text
      caption = nil
      sections << {heading: heading}
    when RDoc::Markup::Paragraph
      caption = part.parts.map(&:to_s).join(' ')
      sections << {heading: heading, text: caption}
    when RDoc::Markup::Verbatim
      sections << {heading: heading, caption: caption, language: part.format, code: part.text}
      caption = nil
    else
      caption = nil
    end
  end
  sections
end

def marked_pair(parts, options)
  fail_marker, pass_marker = options.values_at(:fail_marker, :pass_marker)
  return unless fail_marker && pass_marker

  pairs = {}
  labels = {fail: fail_marker, pass: pass_marker}
  parts.each do |part|
    next unless part[:code]

    lines = part[:code].lines
    markers = lines.each_with_index.each_with_object([]) do |(line, index), entries|
      text = line.strip
      key, = labels.find do |_, markers|
        markers.any? { |marker| text == marker || text.start_with?(marker + ' ') }
      end
      entries << [index, key] if key
    end
    next if markers.empty?

    setup = lines[0...markers.first[0]].join.rstrip
    markers.each_with_index do |(start, key), index|
      limit = markers[index + 1]&.first || lines.length
      code = lines[(start + 1)...limit].join.rstrip
      next if code.strip.empty?

      context = [part[:heading], part[:language], setup]
      cases = (pairs[context] ||= {})
      cases[key] ||= code
      return {setup: setup, fail: cases[:fail], pass: cases[:pass]} if cases[:fail] && cases[:pass]
    end
  end
  nil
end

def labeled_pair(parts, field, fail_label, pass_label)
  return unless fail_label && pass_label

  invalid = parts.select { |part| part[:code] && (part[field].to_s.lines.map(&:strip) & Array(fail_label)).any? }
  valid = parts.select { |part| part[:code] && (part[field].to_s.lines.map(&:strip) & Array(pass_label)).any? }
  invalid.each do |before|
    after = valid.find { |part| part[:language] == before[:language] }
    return {fail: before[:code].rstrip, pass: after[:code].rstrip} if after
  end
  nil
end

def read_document(row, options)
  rule, version, url, summary = row.values_at('rule', 'version', 'url', 'summary')
  result = {rule: rule, version: version, url: url, summary: summary}
  begin
    uri = URI(url)
    raise ArgumentError, 'Expected an HTTPS Markdown source URL' unless uri.is_a?(URI::HTTPS)
    text = uri.open(open_timeout: 12, read_timeout: 20, &:read).force_encoding(Encoding::UTF_8)
    parts = parse_document(text)
    pair = marked_pair(parts, options) ||
      labeled_pair(parts, :heading, *options.values_at(:fail_heading, :pass_heading)) ||
      labeled_pair(parts, :caption, *options.values_at(:fail_caption, :pass_caption))
    introduction = parts.take_while { |part| !part[:code] }.map { |part| part[:text] }.compact
    result.merge(introduction: introduction).merge(pair ? {pair: pair} : {parts: parts})
  rescue StandardError => error
    result.merge(error: error.message)
  end
end

def document_rows(path, options)
  rows = CSV.read(path, headers: true, col_sep: "\t")
  template = options[:docs_template]
  if template
    unless rows.headers == %w[version label link release_quote] && template.include?('{version}') && template.include?('{label}')
      abort 'Use release-list TSV with a URL containing {version} and {label}'
    end
    return rows.map do |row|
      version, label = row.values_at('version', 'label')
      rule = label.include?('/') || !options[:namespace] ? label : "#{options[:namespace]}/#{label}"
      url = template.gsub(/\{(version|label)\}/) { $1 == 'version' ? version : label.split('/').last }
      {'rule' => rule, 'version' => version, 'url' => url}
    end
  end
  unless [%w[rule version url], %w[rule version url summary]].include?(rows.headers)
    abort 'Expected rule, version, url, and optional summary columns'
  end
  rows
end

rows = document_rows(ARGV.first, options)

results = rows.each_slice(8).flat_map do |batch|
  batch.map { |row| Thread.new { read_document(row, options) } }.map(&:value)
end
if options[:draft_tsv]
  CSV.open(options[:draft_tsv], 'w', col_sep: "\t") do |table|
    table << %w[version rule url summary fail pass setup example_source]
    results.each do |result|
      pair = result[:pair]
      next unless pair

      fail, pass = pair.values_at(:fail, :pass).map do |code|
        [pair[:setup], code].reject { |part| part.nil? || part.empty? }.join("\n")
      end
      table << [result[:version], result[:rule], result[:url], result[:summary], fail, pass, nil, result[:url]]
    end
  end
end
if options[:briefs]
  File.open(options[:briefs], 'w:UTF-8') do |stream|
    results.each do |result|
      brief = result.slice(:version, :rule, :url, :introduction, :pair, :error)
      stream.puts(JSON.generate(brief))
    end
  end
end
puts JSON.generate(results)
